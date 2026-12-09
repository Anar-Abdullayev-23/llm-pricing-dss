"""Tests for the orchestrator.

The point of these is the fail-closed guarantee: when the model returns a price the
engine did not compute, the narrative must be withheld rather than shown. Everything
runs offline against FakeLLM.

P3 verifies the model's *selection* against the engine. P4 adds groundedness.py, which
extends the same path to every number in the prose.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from pricing_dss.config import DATABASE_URL, MAX_LLM_CALLS_PER_REPORT, MODEL_ID
from pricing_dss.pricing import competitor_based, cost_plus, dynamic, value_based
from pricing_dss.schemas import EngineOutput, ProductFacts, Recommendation
from pricing_dss.service import (
    PricingParams,
    build_engine_output,
    log_run,
    recommend,
    verify_selection,
)
from tests.conftest import FakeLLM

SQLITE_PREFIX = "sqlite:///"

FACTS = ProductFacts(
    product_id="bed1",
    category="bed_bath_table",
    current_price=39.24,
    unit_cost=25.99,
    cost_source="proxy_v1",
    our_score=4.0,
    competitor_avg_score=3.97,
    periods_of_history=16,
)

ENGINE = EngineOutput(
    facts=FACTS,
    results=[
        cost_plus(unit_cost=25.99, markup_pct=0.35),
        competitor_based([74.0, 39.24, 39.24], position="match"),
        value_based(reference_price=39.24, our_score=4.0, competitor_avg_score=3.97),
        dynamic(base_price=39.24, demand=0.842, trailing_periods=15),
    ],
)


def recommendation(method: str = "cost_plus", price: float | None = None) -> Recommendation:
    """A well-formed recommendation; price defaults to the engine's figure for `method`."""
    if price is None:
        price = ENGINE.price_for(method) or 0.0
    return Recommendation(
        recommended_method=method,  # type: ignore[arg-type]
        recommended_price=price,
        justification="Cost-plus protects the margin on a derived-proxy cost.",
        risks=["Unit cost is a derived proxy.", "Competitor anchor is near our own price."],
        confidence="medium",
        cited_numbers=[price],
    )


def database_exists() -> bool:
    if not DATABASE_URL.startswith(SQLITE_PREFIX):
        return True
    return Path(DATABASE_URL.removeprefix(SQLITE_PREFIX)).exists()


needs_db = pytest.mark.skipif(
    not database_exists(),
    reason="no database; run: uv run python -m pricing_dss.load_data",
)


@contextmanager
def rolled_back_session() -> Iterator[Session]:
    """A session that never commits.

    llm_runs is the source of the thesis's cost and groundedness metrics, so a test must
    not leave fabricated rows in it. Writes are visible inside the block via autoflush
    and discarded on exit.
    """
    from pricing_dss.database import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# ----------------------------------------------------------------- verify_selection


def test_a_price_matching_the_engine_passes():
    assert verify_selection(ENGINE, recommendation("cost_plus")) == []


def test_a_price_the_engine_never_computed_is_rejected():
    problems = verify_selection(ENGINE, recommendation("cost_plus", price=41.00))
    assert len(problems) == 1
    assert "41.00" in problems[0]
    assert "35.09" in problems[0], "the message must name the engine's own figure"


def test_a_price_belonging_to_a_different_method_is_rejected():
    # 39.24 is the competitor price, not the cost-plus price.
    assert verify_selection(ENGINE, recommendation("cost_plus", price=39.24)) != []


def test_a_half_cent_difference_is_tolerated_as_rounding():
    assert verify_selection(ENGINE, recommendation("cost_plus", price=35.09 + 0.005)) == []


# ----------------------------------------------------------------- recommend


def test_a_grounded_recommendation_is_returned_on_the_first_attempt():
    llm = FakeLLM(recommendation("competitor_based"))
    report = recommend(ENGINE, llm)

    assert report.recommendation is not None
    assert report.recommendation.recommended_method == "competitor_based"
    assert report.withheld_reason is None
    assert report.attempts == 1
    assert llm.call_count == 1


def test_an_invented_price_triggers_one_retry_that_is_told_what_was_wrong():
    llm = FakeLLM(
        recommendation("cost_plus", price=41.00),  # invented
        recommendation("cost_plus"),  # corrected
    )
    report = recommend(ENGINE, llm)

    assert report.recommendation is not None, "the retry should have been accepted"
    assert report.attempts == 2
    assert llm.feedback_seen[0] == [], "the first call gets no feedback"
    assert "41.00" in llm.feedback_seen[1][0], "the retry must be told which number failed"


def test_a_second_failure_withholds_the_narrative():
    llm = FakeLLM(recommendation("cost_plus", price=41.00))  # repeats, never corrects
    report = recommend(ENGINE, llm)

    assert report.recommendation is None, "narrative must be withheld, not shown"
    assert report.withheld_reason is not None
    assert "41.00" in report.withheld_reason
    assert report.attempts == MAX_LLM_CALLS_PER_REPORT


def test_the_engine_output_survives_a_withheld_narrative():
    # The deterministic table is still shown when the LLM is not trusted.
    report = recommend(ENGINE, FakeLLM(recommendation("cost_plus", price=41.00)))
    assert len(report.engine.results) == 4
    assert report.engine.price_for("cost_plus") == 35.09


def test_the_call_cap_is_never_exceeded():
    llm = FakeLLM(recommendation("cost_plus", price=41.00))
    recommend(ENGINE, llm)
    assert llm.call_count == MAX_LLM_CALLS_PER_REPORT


def test_tokens_accumulate_across_attempts():
    one = recommend(ENGINE, FakeLLM(recommendation("cost_plus")))
    two = recommend(ENGINE, FakeLLM(recommendation("cost_plus", price=41.00)))

    assert one.prompt_tokens == 100
    assert two.prompt_tokens == 200, "a retry costs a second prompt and must be billed"
    assert two.completion_tokens == 100


def test_an_api_failure_fails_closed_instead_of_propagating():
    report = recommend(ENGINE, FakeLLM(error=RuntimeError("503 overloaded")))

    assert report.recommendation is None
    assert report.withheld_reason is not None
    assert "503 overloaded" in report.withheld_reason


# ----------------------------------------------------------------- database-backed


@needs_db
def test_build_engine_output_assembles_four_methods_from_the_database():
    from pricing_dss.database import get_session

    with get_session() as session:
        engine = build_engine_output(session, "bed1", PricingParams())

    assert [r.method for r in engine.results] == [
        "cost_plus",
        "competitor_based",
        "value_based",
        "dynamic",
    ]
    assert engine.facts.product_id == "bed1"
    assert engine.facts.unit_cost > 0
    assert engine.facts.cost_source == "proxy_v1"


@needs_db
def test_a_cost_override_is_labelled_as_the_users_figure():
    from pricing_dss.database import get_session

    with get_session() as session:
        engine = build_engine_output(session, "bed1", PricingParams(unit_cost_override=500.0))

    assert engine.facts.unit_cost == 500.0
    assert engine.facts.cost_source == "user_override"


@needs_db
def test_log_run_appends_one_row_per_report():
    from sqlalchemy import func, select

    from pricing_dss.models import LlmRun

    report = recommend(ENGINE, FakeLLM(recommendation("cost_plus")))

    with rolled_back_session() as session:
        before = session.scalar(select(func.count()).select_from(LlmRun)) or 0
        log_run(session, report)
        after = session.scalar(select(func.count()).select_from(LlmRun)) or 0
        row = session.scalars(select(LlmRun).order_by(LlmRun.id.desc()).limit(1)).one()

        assert after == before + 1
        assert row.product_id == "bed1"
        assert row.model_id == MODEL_ID
        assert row.groundedness_passed is True
        assert row.prompt_tokens == 100
        assert row.retry_count == 0


@needs_db
def test_a_withheld_narrative_is_logged_as_a_failure():
    from sqlalchemy import select

    from pricing_dss.models import LlmRun

    report = recommend(ENGINE, FakeLLM(recommendation("cost_plus", price=41.00)))

    with rolled_back_session() as session:
        log_run(session, report)
        row = session.scalars(select(LlmRun).order_by(LlmRun.id.desc()).limit(1)).one()

        assert row.groundedness_passed is False
        assert row.retry_count == 1, "one retry beyond the first attempt"


# ----------------------------------------------------------------- groundedness (P4)


def tampered(price: float = 35.09) -> Recommendation:
    """A correct selection with an invented figure smuggled into the prose.

    This is the P4 acceptance scenario and the one P3 could not catch: the price is the
    engine's own, so verify_selection is satisfied; only the groundedness check sees the
    41.00 in the narrative.
    """
    return Recommendation(
        recommended_method="cost_plus",
        recommended_price=price,
        justification="Cost-plus gives 35.09, leaving a healthy margin of 41.00 per unit.",
        risks=["Unit cost is a derived proxy.", "Competitors sit near our price."],
        confidence="medium",
        cited_numbers=[35.09],
    )


def test_the_p3_selection_check_alone_would_let_the_tampered_response_through():
    # Establishes that the following tests exercise groundedness and not the older
    # check. Without this, a passing test proves nothing about the new code.
    assert verify_selection(ENGINE, tampered()) == []


def test_an_invented_number_in_the_prose_withholds_the_narrative():
    report = recommend(ENGINE, FakeLLM(tampered()))

    assert report.recommendation is None, "narrative must be withheld"
    assert report.withheld_reason is not None
    assert "41" in report.withheld_reason
    assert len(report.engine.results) == 4, "the engine table must survive"


def test_the_retry_is_told_which_prose_number_failed():
    llm = FakeLLM(tampered(), recommendation("cost_plus"))
    report = recommend(ENGINE, llm)

    assert report.recommendation is not None, "the corrected retry should be accepted"
    assert "41" in llm.feedback_seen[1][0]


def test_the_report_carries_the_groundedness_evidence():
    report = recommend(ENGINE, FakeLLM(recommendation("cost_plus")))

    assert report.groundedness is not None
    assert report.groundedness.passed
    assert report.groundedness.allowed_count > 0, "the allow-set size is thesis evidence"


def test_a_withheld_report_still_carries_its_groundedness_report():
    report = recommend(ENGINE, FakeLLM(tampered()))

    assert report.groundedness is not None
    assert not report.groundedness.passed
    assert 41.0 in report.groundedness.unsupported


def test_the_engine_computes_percentage_deltas_so_the_model_need_not():
    assert ENGINE.vs_current_pct == {}, "the hand-built fixture has none"


@needs_db
def test_build_engine_output_populates_the_percentage_deltas():
    from pricing_dss.database import get_session

    with get_session() as session:
        engine = build_engine_output(session, "bed1", PricingParams())

    assert set(engine.vs_current_pct) == {
        "cost_plus",
        "competitor_based",
        "value_based",
        "dynamic",
    }
    expected = round((engine.price_for("cost_plus") / engine.facts.current_price - 1) * 100, 2)
    assert engine.vs_current_pct["cost_plus"] == expected
