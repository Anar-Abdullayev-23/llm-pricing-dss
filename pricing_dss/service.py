"""Orchestrator: a product plus parameters in, a report bundle out.

Reads the database, runs all four deterministic methods, asks the model to select one,
verifies the selection against the engine, and logs the attempt to llm_runs.

The verification here is deliberately narrow: it checks that the price the model reports
is one the engine actually computed. P4 adds groundedness.py, which extends the same
fail-closed path to every number in the prose.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import mean, median
from typing import Protocol

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from pricing_dss.config import (
    MAX_LLM_CALLS_PER_REPORT,
    MIN_PERIODS_FOR_DYNAMIC,
    MODEL_ID,
    PRICE_TOLERANCE,
)
from pricing_dss.models import LlmRun
from pricing_dss.pricing import (
    Position,
    PriceResult,
    competitor_based,
    cost_plus,
    demand_index,
    dynamic,
    value_based,
)
from pricing_dss.queries import (
    get_cost,
    get_latest_competitor_prices,
    get_product,
    get_sales_history,
)
from pricing_dss.schemas import EngineOutput, LlmCall, ProductFacts, Recommendation


class Recommender(Protocol):
    """What service.py needs from an LLM. Satisfied by llm.py's AnthropicRecommender and
    by the test suite's FakeLLM without either inheriting anything."""

    def recommend(self, engine: EngineOutput, feedback: Sequence[str] | None = None) -> LlmCall: ...


class PricingParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    markup_pct: float = 0.35
    position: Position = "match"
    delta_pct: float = 0.05
    max_premium_pct: float = 0.20
    sensitivity: float = 0.15
    unit_cost_override: float | None = None
    competitor_prices_override: list[float] | None = None


@dataclass(frozen=True)
class Report:
    """One recommendation attempt, start to finish.

    `recommendation is None` is the fail-closed state: the engine table is still shown,
    the narrative is not. The remaining fields are exactly one llm_runs row.
    """

    engine: EngineOutput
    recommendation: Recommendation | None
    withheld_reason: str | None
    attempts: int
    model_id: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    raw_json: str


def build_engine_output(session: Session, product_id: str, params: PricingParams) -> EngineOutput:
    product = get_product(session, product_id)
    if product is None:
        raise ValueError(f"unknown product: {product_id}")

    rows = get_sales_history(session, product_id)
    prices = [h.unit_price for h in rows]
    quantities = [h.qty for h in rows]
    current_price = prices[-1]

    competitor_rows = get_latest_competitor_prices(session, product_id)
    competitor_avg_score = mean([c.score for c in competitor_rows]) if competitor_rows else 0.0

    cost_row = get_cost(session, product_id)
    if params.unit_cost_override is not None:
        unit_cost = params.unit_cost_override
        cost_source = "user_override"
    else:
        unit_cost = cost_row.unit_cost if cost_row else 0.0
        cost_source = cost_row.cost_source if cost_row else "none"

    competitor_prices = params.competitor_prices_override or [c.price for c in competitor_rows]
    demand, trailing_periods = demand_index(quantities)

    results: list[PriceResult] = [
        cost_plus(unit_cost=unit_cost, markup_pct=params.markup_pct),
        competitor_based(
            competitor_prices=competitor_prices,
            position=params.position,
            delta_pct=params.delta_pct,
            unit_cost=unit_cost,
            our_current_price=current_price,
        ),
        value_based(
            reference_price=median(competitor_prices) if competitor_prices else current_price,
            our_score=product.latest_score,
            competitor_avg_score=competitor_avg_score,
            max_premium_pct=params.max_premium_pct,
            unit_cost=unit_cost,
        ),
        dynamic(
            base_price=current_price,
            demand=demand,
            trailing_periods=trailing_periods,
            sensitivity=params.sensitivity,
            unit_cost=unit_cost,
            min_periods=MIN_PERIODS_FOR_DYNAMIC,
        ),
    ]

    facts = ProductFacts(
        product_id=product_id,
        category=product.category,
        current_price=current_price,
        unit_cost=unit_cost,
        cost_source=cost_source,
        our_score=product.latest_score,
        competitor_avg_score=competitor_avg_score,
        periods_of_history=len(rows),
    )
    return EngineOutput(facts=facts, results=results)


def verify_selection(engine: EngineOutput, recommendation: Recommendation) -> list[str]:
    """Problems with the model's selection. An empty list means it is trustworthy."""
    engine_price = engine.price_for(recommendation.recommended_method)
    if engine_price is None:
        return [f"Method {recommendation.recommended_method} is not in the engine output."]
    if abs(recommendation.recommended_price - engine_price) > PRICE_TOLERANCE:
        return [
            f"Price {recommendation.recommended_price:.2f} is not a number this engine "
            f"produced; the {recommendation.recommended_method} price is "
            f"{engine_price:.2f}. Select one of the four engine prices."
        ]
    return []


def recommend(engine: EngineOutput, recommender: Recommender) -> Report:
    feedback: list[str] = []
    prompt_tokens = completion_tokens = latency_ms = 0
    raw_json = ""

    for attempt in range(1, MAX_LLM_CALLS_PER_REPORT + 1):
        try:
            call = recommender.recommend(engine, feedback)
        except Exception as error:
            # The API is the one dependency that can fail for reasons the code cannot
            # fix. Fail closed so the deterministic table still renders.
            return Report(
                engine=engine,
                recommendation=None,
                withheld_reason=f"The model could not be reached: {error}",
                attempts=attempt,
                model_id=MODEL_ID,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                raw_json=raw_json,
            )

        prompt_tokens += call.prompt_tokens
        completion_tokens += call.completion_tokens
        latency_ms += call.latency_ms
        raw_json = call.raw_json

        problems = verify_selection(engine, call.recommendation)
        if not problems:
            return Report(
                engine=engine,
                recommendation=call.recommendation,
                withheld_reason=None,
                attempts=attempt,
                model_id=MODEL_ID,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                raw_json=raw_json,
            )
        feedback = problems

    return Report(
        engine=engine,
        recommendation=None,
        withheld_reason=" ".join(feedback),
        attempts=MAX_LLM_CALLS_PER_REPORT,
        model_id=MODEL_ID,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
        raw_json=raw_json,
    )


def log_run(session: Session, report: Report) -> None:
    session.add(
        LlmRun(
            product_id=report.engine.facts.product_id,
            created_at=datetime.now(UTC),
            model_id=report.model_id,
            prompt_tokens=report.prompt_tokens,
            completion_tokens=report.completion_tokens,
            latency_ms=report.latency_ms,
            groundedness_passed=report.recommendation is not None,
            retry_count=report.attempts - 1,
            raw_json=report.raw_json,
        )
    )


def build_report(
    session: Session, product_id: str, params: PricingParams, recommender: Recommender
) -> Report:
    engine = build_engine_output(session, product_id, params)
    report = recommend(engine, recommender)
    log_run(session, report)
    return report
