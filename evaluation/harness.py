"""The evaluation harness: cases in, one CSV row per run out.

Everything measurable is already recorded per call - `llm_runs` carries model, tokens,
latency, groundedness outcome and retry count - so this module aggregates rather than
measures. Its own arithmetic (USD cost, pass-rate, the margin sweep) is unit-tested,
because a wrong figure here becomes a wrong result in the thesis.

`OfflineRecommender` lives here rather than in `tests/` because it is not a test double:
it is how the harness is exercised and debugged without spending money, and its rows are
labelled `mode=offline` so they can never be mistaken for measurements of a real model.
"""

import csv
import json
from collections.abc import Sequence
from pathlib import Path
from statistics import mean, median
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from pricing_dss.config import PROJECT_ROOT, cost_usd
from pricing_dss.queries import get_cost
from pricing_dss.schemas import EngineOutput, LlmCall, Recommendation
from pricing_dss.service import (
    PricingParams,
    Recommender,
    Report,
    build_engine_output,
    log_run,
    recommend,
)

EVAL_DIR = PROJECT_ROOT / "evaluation"
CASES_PATH = EVAL_DIR / "eval_cases.json"
RESULTS_DIR = EVAL_DIR / "results"

# The sweep the evaluation chapter reports (ASSUMPTIONS.md #1). 0.35 is the stored
# figure, so that column comes from the base pass rather than a second run.
SWEEP_MARGINS = (0.25, 0.35, 0.45)


class EvalCase(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    product_id: str
    # What this case is in the set to exercise. Travels into the CSV so a row is
    # readable without the JSON next to it.
    probes: str
    params: dict[str, Any] = {}

    def pricing_params(self, **overrides: Any) -> PricingParams:
        return PricingParams(**{**self.params, **overrides})

    def pins_unit_cost(self) -> bool:
        """True when the case supplies its own unit cost, which no margin can move."""
        return self.params.get("unit_cost_override") is not None


class EvalRow(BaseModel):
    """One run. Field order is the CSV column order."""

    model_config = ConfigDict(frozen=True)

    mode: str
    case_id: str
    product_id: str
    category: str
    probes: str
    assumed_margin: float
    cost_source: str
    unit_cost: float
    current_price: float
    markup_pct: float
    position: str
    delta_pct: float
    max_premium_pct: float
    sensitivity: float
    price_cost_plus: float | None
    price_competitor_based: float | None
    price_value_based: float | None
    price_dynamic: float | None
    warned_methods: str
    selected_method: str
    recommended_price: float | None
    vs_current_pct: float | None
    confidence: str
    groundedness_passed: bool
    allowed_count: int
    unsupported_count: int
    unsupported_numbers: str
    withheld: bool
    withheld_reason: str
    attempts: int
    retries: int
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    cost_usd: float | None
    model_id: str


class Aggregates(BaseModel):
    model_config = ConfigDict(frozen=True)

    cases: int
    passed: int
    withheld: int
    pass_rate: float
    first_attempt_passes: int
    mean_retries: float
    mean_latency_ms: float
    median_latency_ms: float
    max_latency_ms: int
    mean_allowed_count: float
    prompt_tokens: int
    completion_tokens: int
    total_cost_usd: float
    cost_per_recommendation: float
    method_mix: dict[str, int]


def load_cases(path: Path = CASES_PATH) -> list[EvalCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = [EvalCase(**entry) for entry in raw]

    seen: set[str] = set()
    for case in cases:
        if case.id in seen:
            raise ValueError(f"duplicate case id: {case.id}")
        seen.add(case.id)
    return cases


def proxy_unit_cost(stored_unit_cost: float, stored_margin: float, target_margin: float) -> float:
    """The cost proxy recomputed at another assumed margin.

    The loader derived `unit_cost = median(unit_price) * (1 - assumed_margin)`, so the
    median it used can be recovered and the formula re-applied. This keeps the sweep a
    run-time override rather than a database rebuild - at the cost of labelling swept
    rows `user_override`, which the CSV records.
    """
    if stored_margin >= 1.0:
        raise ValueError("stored_margin must be below 1.0")
    median_price = stored_unit_cost / (1 - stored_margin)
    return round(median_price * (1 - target_margin), 2)


def params_for_margin(
    session: Session, case: EvalCase, margin: float | None
) -> tuple[PricingParams, float, float]:
    """The case's parameters, plus the margin and unit cost the run will use."""
    cost_row = get_cost(session, case.product_id)
    stored_margin = cost_row.assumed_margin if cost_row else 0.0
    stored_cost = cost_row.unit_cost if cost_row else 0.0

    if margin is None or margin == stored_margin or case.pins_unit_cost():
        return case.pricing_params(), stored_margin, stored_cost

    swept = proxy_unit_cost(stored_cost, stored_margin, margin)
    return case.pricing_params(unit_cost_override=swept), margin, swept


def row_from_report(
    case: EvalCase,
    params: PricingParams,
    report: Report,
    mode: str,
    margin: float,
) -> EvalRow:
    engine = report.engine
    found = report.recommendation
    grounded = report.groundedness
    unsupported = list(grounded.unsupported) if grounded else []

    return EvalRow(
        mode=mode,
        case_id=case.id,
        product_id=case.product_id,
        category=engine.facts.category,
        probes=case.probes,
        assumed_margin=margin,
        cost_source=engine.facts.cost_source,
        unit_cost=engine.facts.unit_cost,
        current_price=engine.facts.current_price,
        markup_pct=params.markup_pct,
        position=params.position,
        delta_pct=params.delta_pct,
        max_premium_pct=params.max_premium_pct,
        sensitivity=params.sensitivity,
        price_cost_plus=engine.price_for("cost_plus"),
        price_competitor_based=engine.price_for("competitor_based"),
        price_value_based=engine.price_for("value_based"),
        price_dynamic=engine.price_for("dynamic"),
        warned_methods="|".join(r.method for r in engine.results if r.warnings),
        selected_method=found.recommended_method if found else "",
        recommended_price=found.recommended_price if found else None,
        vs_current_pct=engine.vs_current_pct.get(found.recommended_method) if found else None,
        confidence=found.confidence if found else "",
        groundedness_passed=found is not None,
        allowed_count=grounded.allowed_count if grounded else 0,
        unsupported_count=len(unsupported),
        unsupported_numbers="|".join(f"{value:g}" for value in unsupported),
        withheld=found is None,
        withheld_reason=report.withheld_reason or "",
        attempts=report.attempts,
        retries=report.attempts - 1,
        prompt_tokens=report.prompt_tokens,
        completion_tokens=report.completion_tokens,
        latency_ms=report.latency_ms,
        cost_usd=cost_usd(report.model_id, report.prompt_tokens, report.completion_tokens),
        model_id=report.model_id,
    )


def run_case(
    session: Session,
    case: EvalCase,
    recommender: Recommender,
    mode: str,
    margin: float | None = None,
) -> EvalRow:
    """One case, start to finish. The run is staged in `session`; the caller decides
    whether it is committed, so a dry run leaves no evidence behind."""
    params, used_margin, _ = params_for_margin(session, case, margin)
    engine = build_engine_output(session, case.product_id, params)
    report = recommend(engine, recommender)
    log_run(session, report)
    return row_from_report(case, params, report, mode, used_margin)


def aggregate(rows: Sequence[EvalRow]) -> Aggregates:
    if not rows:
        return Aggregates(
            cases=0,
            passed=0,
            withheld=0,
            pass_rate=0.0,
            first_attempt_passes=0,
            mean_retries=0.0,
            mean_latency_ms=0.0,
            median_latency_ms=0.0,
            max_latency_ms=0,
            mean_allowed_count=0.0,
            prompt_tokens=0,
            completion_tokens=0,
            total_cost_usd=0.0,
            cost_per_recommendation=0.0,
            method_mix={},
        )

    shown = [row for row in rows if not row.withheld]
    total_cost = sum(row.cost_usd or 0.0 for row in rows)

    mix: dict[str, int] = {}
    for row in shown:
        mix[row.selected_method] = mix.get(row.selected_method, 0) + 1

    return Aggregates(
        cases=len(rows),
        passed=len(shown),
        withheld=len(rows) - len(shown),
        pass_rate=len(shown) / len(rows),
        first_attempt_passes=sum(1 for row in shown if row.retries == 0),
        mean_retries=mean(row.retries for row in rows),
        mean_latency_ms=mean(row.latency_ms for row in rows),
        median_latency_ms=median(row.latency_ms for row in rows),
        max_latency_ms=max(row.latency_ms for row in rows),
        mean_allowed_count=mean(row.allowed_count for row in rows),
        prompt_tokens=sum(row.prompt_tokens for row in rows),
        completion_tokens=sum(row.completion_tokens for row in rows),
        total_cost_usd=total_cost,
        # Per *usable* recommendation: a withheld narrative still cost tokens, and
        # pretending otherwise would understate the price of the safety guarantee.
        cost_per_recommendation=total_cost / len(shown) if shown else 0.0,
        method_mix=mix,
    )


def write_rows(rows: Sequence[EvalRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(EvalRow.model_fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if v is None else v for k, v in row.model_dump().items()})


class OfflineRecommender:
    """A deterministic stand-in that satisfies the Recommender protocol without a key.

    It is NOT a measurement of model behaviour: it selects by a fixed rule and writes a
    sentence assembled from engine figures, so it always passes groundedness. Its purpose
    is to prove the harness end to end - CSV, aggregates, figures, the margin sweep -
    before any money is spent, and to keep that path debuggable afterwards. Rows it
    produces carry `mode=offline`.
    """

    # Preference order when several methods are unwarned: a mid-field method first.
    ORDER = ("competitor_based", "dynamic", "value_based", "cost_plus")

    def recommend(self, engine: EngineOutput, feedback: Sequence[str] | None = None) -> LlmCall:
        clean = [result for result in engine.results if not result.warnings]
        pool = clean or list(engine.results)
        chosen = min(pool, key=lambda result: self.ORDER.index(result.method))

        change = engine.vs_current_pct.get(chosen.method)
        facts = engine.facts
        direction = "above" if (change or 0) > 0 else "below"
        cited = [chosen.recommended_price, facts.current_price, facts.unit_cost]

        sentence = (
            f"The {chosen.method} price of {chosen.recommended_price:.2f} is the steadiest "
            f"of the four candidates for this product."
        )
        if change:
            sentence += f" It sits {abs(change):.2f} percent {direction} the current price of "
            sentence += f"{facts.current_price:.2f}."
            cited.append(change)
        elif change == 0:
            sentence += f" It matches the current price of {facts.current_price:.2f}."
        if facts.cost_source == "proxy_v1":
            sentence += (
                f" The unit cost of {facts.unit_cost:.2f} is a derived proxy, not a measured "
                f"figure, so the margin it implies is indicative only."
            )

        recommendation = Recommendation(
            recommended_method=chosen.method,
            recommended_price=chosen.recommended_price,
            justification=sentence,
            risks=[
                "This narrative was generated offline by a fixed rule, not by a model.",
                "Competitor columns are other products in the same category, not rival listings.",
            ],
            confidence="low",
            cited_numbers=cited,
        )
        prompt_tokens = len(engine.model_dump_json()) // 4
        return LlmCall(
            recommendation=recommendation,
            prompt_tokens=prompt_tokens,
            completion_tokens=len(sentence) // 4,
            latency_ms=0,
            raw_json=json.dumps(
                {"source": "offline stand-in, no API call", **recommendation.model_dump()}
            ),
        )
