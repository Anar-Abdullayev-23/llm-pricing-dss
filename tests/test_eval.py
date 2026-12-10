"""Tests for the evaluation harness.

The harness turns the system into the numbers O6 asks for, so its arithmetic is as
load-bearing as the engine's: a wrong cost or pass-rate would be a wrong thesis result.

Everything here is offline. The harness's own live mode is the one place in the project
that calls the API (CLAUDE.md hard rule 2), and nothing in this file goes near it.
"""

import csv
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from evaluation import harness, run_eval
from evaluation.figures import write_all
from evaluation.harness import (
    CASES_PATH,
    EvalCase,
    EvalRow,
    OfflineRecommender,
    aggregate,
    load_cases,
    proxy_unit_cost,
    row_from_report,
    run_case,
    write_rows,
)
from pricing_dss.config import cost_usd
from pricing_dss.database import get_session
from pricing_dss.groundedness import check
from pricing_dss.models import LlmRun
from pricing_dss.queries import get_product
from pricing_dss.service import (
    PricingParams,
    Report,
    build_engine_output,
    recommend,
    verify_selection,
)
from tests.conftest import FakeLLM
from tests.test_service import ENGINE, recommendation


@contextmanager
def rolled_back_session() -> Iterator[Session]:
    """A session that never commits. llm_runs is thesis evidence; a test must not add
    rows to it (CLAUDE.md)."""
    with get_session() as session:
        try:
            yield session
        finally:
            session.rollback()


def report_for(
    recommended: object | None,
    *,
    attempts: int = 1,
    prompt_tokens: int = 1500,
    completion_tokens: int = 300,
    latency_ms: int = 2000,
) -> Report:
    grounded = check(ENGINE, recommended) if recommended is not None else None  # type: ignore[arg-type]
    return Report(
        engine=ENGINE,
        recommendation=recommended,  # type: ignore[arg-type]
        withheld_reason=None if recommended is not None else "two unverifiable figures",
        groundedness=grounded,
        attempts=attempts,
        model_id="claude-haiku-4-5",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
        raw_json="{}",
    )


CASE = EvalCase(id="c01_x", product_id="bed1", probes="a probe", params={"markup_pct": 0.4})


# --- the case set -----------------------------------------------------------------


def test_the_shipped_case_set_loads() -> None:
    cases = load_cases()
    assert len(cases) >= 15, "the plan calls for roughly fifteen scenarios"
    assert CASES_PATH.exists()


def test_case_ids_are_unique() -> None:
    ids = [case.id for case in load_cases()]
    assert len(ids) == len(set(ids))


def test_a_duplicate_case_id_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    path.write_text(
        '[{"id": "a", "product_id": "bed1", "probes": "x"},'
        ' {"id": "a", "product_id": "bed2", "probes": "y"}]',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(path)


def test_every_case_names_a_product_that_exists() -> None:
    with get_session() as session:
        missing = [c.id for c in load_cases() if get_product(session, c.product_id) is None]
    assert missing == []


def test_every_case_builds_valid_pricing_params() -> None:
    for case in load_cases():
        assert isinstance(case.pricing_params(), PricingParams)


def test_case_params_override_the_defaults() -> None:
    assert CASE.pricing_params().markup_pct == 0.4
    assert CASE.pricing_params().position == "match"


def test_an_unknown_param_is_rejected_rather_than_ignored() -> None:
    case = EvalCase(id="x", product_id="bed1", probes="x", params={"markupp_ct": 0.4})
    with pytest.raises(ValueError):
        case.pricing_params()


# --- cost arithmetic --------------------------------------------------------------


def test_cost_is_token_counts_times_the_published_rate() -> None:
    # Haiku 4.5 is $1 / $5 per million tokens.
    assert cost_usd("claude-haiku-4-5", 1_000, 500) == pytest.approx(0.0035)


def test_cost_of_an_unpriced_model_is_none_rather_than_zero() -> None:
    assert cost_usd("some-model-we-have-no-rate-for", 1_000, 500) is None


def test_a_free_call_costs_nothing() -> None:
    assert cost_usd("claude-haiku-4-5", 0, 0) == 0.0


# --- the margin sweep -------------------------------------------------------------


def test_recomputing_the_proxy_at_another_margin() -> None:
    # 25.99 was derived as median_price * (1 - 0.35), so median_price is 39.98...
    # At a 0.25 margin the same median gives a higher cost.
    assert proxy_unit_cost(25.99, 0.35, 0.25) == pytest.approx(29.99, abs=0.01)
    assert proxy_unit_cost(25.99, 0.35, 0.45) == pytest.approx(21.99, abs=0.01)


def test_the_sweep_leaves_the_stored_margin_untouched() -> None:
    assert proxy_unit_cost(25.99, 0.35, 0.35) == pytest.approx(25.99)


def test_a_margin_of_one_is_rejected_rather_than_dividing_by_zero() -> None:
    with pytest.raises(ValueError):
        proxy_unit_cost(25.99, 1.0, 0.25)


# --- rows -------------------------------------------------------------------------


def test_a_passing_report_becomes_a_row_that_carries_the_selection() -> None:
    report = report_for(recommendation("cost_plus"))
    row = row_from_report(CASE, CASE.pricing_params(), report, mode="offline", margin=0.35)

    assert row.case_id == "c01_x"
    assert row.selected_method == "cost_plus"
    assert row.recommended_price == ENGINE.price_for("cost_plus")
    assert row.groundedness_passed is True
    assert row.withheld is False
    assert row.retries == 0
    assert row.allowed_count > 0


def test_a_withheld_report_becomes_a_row_that_says_so() -> None:
    report = report_for(None, attempts=2)
    row = row_from_report(CASE, CASE.pricing_params(), report, mode="offline", margin=0.35)

    assert row.withheld is True
    assert row.groundedness_passed is False
    assert row.selected_method == ""
    assert row.recommended_price is None
    assert row.retries == 1
    assert row.withheld_reason != ""


def test_a_row_carries_the_four_engine_prices_whatever_the_model_said() -> None:
    row = row_from_report(
        CASE, CASE.pricing_params(), report_for(None), mode="offline", margin=0.35
    )
    assert row.price_cost_plus == ENGINE.price_for("cost_plus")
    assert row.price_competitor_based == ENGINE.price_for("competitor_based")
    assert row.price_value_based == ENGINE.price_for("value_based")
    assert row.price_dynamic == ENGINE.price_for("dynamic")


def test_a_row_carries_its_own_cost_in_usd() -> None:
    report = report_for(recommendation(), prompt_tokens=2_000, completion_tokens=400)
    row = row_from_report(CASE, CASE.pricing_params(), report, mode="offline", margin=0.35)
    assert row.cost_usd == pytest.approx(0.004)


def test_a_row_records_the_margin_the_case_ran_at() -> None:
    row = row_from_report(
        CASE, CASE.pricing_params(), report_for(recommendation()), mode="live", margin=0.25
    )
    assert row.assumed_margin == 0.25
    assert row.mode == "live"


def test_the_unsupported_numbers_land_in_the_row() -> None:
    tampered = recommendation().model_copy(update={"cited_numbers": [41.0, 999.0]})
    row = row_from_report(
        CASE, CASE.pricing_params(), report_for(tampered), mode="offline", margin=0.35
    )
    assert row.unsupported_count == 2
    assert "999" in row.unsupported_numbers


# --- aggregates -------------------------------------------------------------------


def rows_for_aggregation() -> list[EvalRow]:
    params = CASE.pricing_params()
    passed = row_from_report(
        CASE, params, report_for(recommendation("cost_plus"), latency_ms=1_000), "offline", 0.35
    )
    passed_on_retry = row_from_report(
        EvalCase(id="c02", product_id="bed1", probes="p"),
        params,
        report_for(recommendation("dynamic"), attempts=2, latency_ms=3_000),
        "offline",
        0.35,
    )
    withheld = row_from_report(
        EvalCase(id="c03", product_id="bed1", probes="p"),
        params,
        report_for(None, attempts=2, latency_ms=2_000),
        "offline",
        0.35,
    )
    return [passed, passed_on_retry, withheld]


def test_the_pass_rate_is_the_headline_figure() -> None:
    summary = aggregate(rows_for_aggregation())
    assert summary.cases == 3
    assert summary.passed == 2
    assert summary.withheld == 1
    assert summary.pass_rate == pytest.approx(2 / 3)


def test_retries_and_latency_are_averaged_over_every_case() -> None:
    summary = aggregate(rows_for_aggregation())
    assert summary.mean_retries == pytest.approx(2 / 3)
    assert summary.mean_latency_ms == pytest.approx(2_000)
    assert summary.max_latency_ms == 3_000


def test_cost_per_recommendation_counts_only_the_ones_that_were_shown() -> None:
    summary = aggregate(rows_for_aggregation())
    # Three calls at 1500/300 tokens each; two of them produced a usable narrative.
    assert summary.total_cost_usd == pytest.approx(3 * 0.003)
    assert summary.cost_per_recommendation == pytest.approx(3 * 0.003 / 2)


def test_the_method_mix_counts_only_shown_narratives() -> None:
    summary = aggregate(rows_for_aggregation())
    assert summary.method_mix == {"cost_plus": 1, "dynamic": 1}


def test_aggregating_nothing_does_not_divide_by_zero() -> None:
    summary = aggregate([])
    assert summary.cases == 0
    assert summary.pass_rate == 0.0
    assert summary.cost_per_recommendation == 0.0


# --- the CSV ----------------------------------------------------------------------


def test_the_csv_header_is_the_row_schema_in_order(tmp_path: Path) -> None:
    path = tmp_path / "runs.csv"
    write_rows(rows_for_aggregation(), path)

    with path.open(encoding="utf-8", newline="") as handle:
        read = list(csv.reader(handle))

    assert read[0] == list(EvalRow.model_fields)
    assert len(read) == 4


def test_the_csv_round_trips_a_withheld_row(tmp_path: Path) -> None:
    path = tmp_path / "runs.csv"
    write_rows(rows_for_aggregation(), path)

    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert rows[2]["withheld"] == "True"
    assert rows[2]["selected_method"] == ""
    assert rows[2]["recommended_price"] == ""


# --- the offline stand-in ---------------------------------------------------------


def test_the_offline_recommender_cites_only_engine_numbers() -> None:
    """It exists to exercise the harness without a key, so it must clear the same
    checks a real response has to clear - otherwise a dry run proves nothing."""
    with get_session() as session:
        engine = build_engine_output(session, "bed1", PricingParams())

    call = OfflineRecommender().recommend(engine)

    assert check(engine, call.recommendation).passed
    assert verify_selection(engine, call.recommendation) == []


def test_the_offline_recommender_passes_for_every_case() -> None:
    offline = OfflineRecommender()
    with get_session() as session:
        for case in load_cases():
            engine = build_engine_output(session, case.product_id, case.pricing_params())
            report = recommend(engine, offline)
            assert report.recommendation is not None, f"{case.id}: {report.withheld_reason}"


def test_the_offline_recommender_labels_itself_in_the_raw_json() -> None:
    call = OfflineRecommender().recommend(ENGINE)
    assert "offline" in call.raw_json.lower()


def test_the_offline_recommender_avoids_a_method_that_prices_below_cost() -> None:
    with get_session() as session:
        engine = build_engine_output(session, "bed5", PricingParams())
    call = OfflineRecommender().recommend(engine)
    selected = next(r for r in engine.results if r.method == call.recommendation.recommended_method)
    assert selected.warnings == []


# --- running a case ---------------------------------------------------------------


def test_running_a_case_produces_a_row_without_touching_llm_runs() -> None:
    before = 0
    with rolled_back_session() as session:
        row = run_case(session, CASE, FakeLLM(recommendation("cost_plus")), mode="offline")
        assert row.case_id == CASE.id
        assert row.product_id == "bed1"
        assert row.category == "bed_bath_table"
        after = len(list(session.scalars(select(LlmRun))))
    assert after == before + 1, "the run should be staged in the session"

    with get_session() as session:
        committed = len(list(session.scalars(select(LlmRun))))
    assert committed == 0, "a rolled-back session must leave no evidence behind"


def test_running_a_case_at_a_swept_margin_overrides_the_unit_cost() -> None:
    with rolled_back_session() as session:
        base = run_case(session, CASE, OfflineRecommender(), mode="offline")
        swept = run_case(session, CASE, OfflineRecommender(), mode="offline", margin=0.25)

    assert swept.assumed_margin == 0.25
    assert swept.unit_cost > base.unit_cost
    assert swept.cost_source == "user_override"


# --- figures ----------------------------------------------------------------------


def swept_rows() -> list[EvalRow]:
    """The same case at three margins, with the method flipping at the widest."""
    rows = []
    for margin, method in ((0.25, "cost_plus"), (0.35, "cost_plus"), (0.45, "competitor_based")):
        rows.append(
            row_from_report(
                CASE, CASE.pricing_params(), report_for(recommendation(method)), "offline", margin
            )
        )
    return rows


def test_the_three_figures_are_written(tmp_path: Path) -> None:
    paths = write_all(rows_for_aggregation(), swept_rows(), tmp_path)

    assert len(paths) == 3
    for path in paths:
        assert path.exists() and path.stat().st_size > 1_000


def test_a_figure_survives_rows_with_nothing_to_plot(tmp_path: Path) -> None:
    """Every narrative withheld is a real possible outcome, and the figure that reports
    it must not be the thing that crashes the run."""
    withheld = [
        row_from_report(CASE, CASE.pricing_params(), report_for(None), "offline", margin)
        for margin in (0.25, 0.35, 0.45)
    ]
    paths = write_all(withheld, withheld, tmp_path)
    assert all(path.exists() for path in paths)


# --- the runner -------------------------------------------------------------------


def test_the_runner_refuses_a_live_run_with_no_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run_eval, "ANTHROPIC_API_KEY", "")
    assert run_eval.main([]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_the_runner_never_builds_the_api_client_when_offline() -> None:
    recommender, mode = run_eval.build_recommender(offline=True)
    assert mode == "offline"
    assert isinstance(recommender, OfflineRecommender)


def test_an_offline_run_writes_its_evidence_somewhere_else(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An offline CSV must never land where the live one does - it would read as a
    measurement of the model."""
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(harness, "RESULTS_DIR", tmp_path)

    assert run_eval.main(["--offline", "--limit", "2"]) == 0

    assert (tmp_path / "offline" / "eval_runs.csv").exists()
    assert not (tmp_path / "eval_runs.csv").exists()

    with get_session() as session:
        assert list(session.scalars(select(LlmRun))) == []


def test_an_offline_run_covers_the_margin_sweep(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)
    assert run_eval.main(["--offline", "--limit", "2"]) == 0

    with (tmp_path / "offline" / "margin_sensitivity.csv").open(encoding="utf-8") as handle:
        margins = {row["assumed_margin"] for row in csv.DictReader(handle)}

    assert margins == {"0.25", "0.35", "0.45"}


def test_a_model_that_invents_a_price_produces_a_withheld_row() -> None:
    """The fail-closed path has to reach the CSV, or the pass-rate column would only
    ever be able to report success."""
    invented = recommendation("cost_plus", price=41.0)
    with rolled_back_session() as session:
        row = run_case(session, CASE, FakeLLM(invented), mode="offline")

    assert row.withheld is True
    assert row.groundedness_passed is False
    assert row.retries == 1, "it should have been given one corrective retry"
    assert "41" in row.withheld_reason
    assert row.price_cost_plus is not None, "the engine table survives the withholding"


def test_one_unusable_case_does_not_end_the_whole_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """In live mode the calls already made have been paid for. One bad product must not
    throw the rest of the set away."""
    cases = tmp_path / "cases.json"
    cases.write_text(
        '[{"id": "good", "product_id": "bed1", "probes": "x"},'
        ' {"id": "bad", "product_id": "no_such_product", "probes": "y"}]',
        encoding="utf-8",
    )
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)

    code = run_eval.main(["--offline", "--no-sweep", "--cases", str(cases)])

    assert code == 1, "a skipped case should be visible in the exit code"
    assert "bad" in capsys.readouterr().err

    with (tmp_path / "offline" / "eval_runs.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["case_id"] for row in rows] == ["good"]


def test_a_case_with_a_hand_entered_cost_is_not_swept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The margin assumption only moves the proxy. Sweeping a pinned cost would buy
    three identical rows with real tokens."""
    cases = tmp_path / "cases.json"
    cases.write_text(
        '[{"id": "pinned", "product_id": "bed1", "probes": "x",'
        ' "params": {"unit_cost_override": 20.0}}]',
        encoding="utf-8",
    )
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)

    assert run_eval.main(["--offline", "--cases", str(cases)]) == 0

    with (tmp_path / "offline" / "margin_sensitivity.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["cost_source"] == "user_override"
