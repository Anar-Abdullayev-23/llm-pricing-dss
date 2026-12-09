"""Verifies that every number the model wrote came from the engine.

This is the mechanism behind the thesis's central claim. The engine's own figures form
an allow-set; every number in the model's prose and in its self-declared `cited_numbers`
must match one of them. Anything left over is unsupported, and `service.py` withholds
the narrative rather than show it.

The checker is biased towards flagging. A false failure costs a retry and at worst a
withheld narrative, with the deterministic table still on screen. A false pass presents
an unverified figure to a business owner as though the engine produced it.

Decimal rather than float throughout: the allow-set is built by rounding, and binary
floats make 35.09 round to something that is not quite 35.09.
"""

import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from pricing_dss.schemas import EngineOutput, Recommendation

# Generic rhetorical integers. "Of the 4 methods, 2 are viable" is not a numeric claim
# about this product, and flagging it would make the check useless in practice.
SAFE_LITERALS = {Decimal(0), Decimal(1), Decimal(2), Decimal(3), Decimal(100)}

RELATIVE_TOLERANCE = Decimal("0.01")
ROUNDINGS = (0, 1, 2)

# Either a thousands-separated run (1,234.56 / 1 234) or a plain number. The separated
# branch demands exactly three digits after each separator, so "methods 1, 2 and 3" is
# read as three integers rather than one glued number.
NUMBER_PATTERN = re.compile(r"-?\d{1,3}(?:[,\s]\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?")


class GroundednessReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    passed: bool
    unsupported: list[float]
    allowed_count: int

    def problems(self) -> list[str]:
        """Retry feedback, phrased so the model can act on it."""
        if self.passed:
            return []
        figures = ", ".join(f"{value:g}" for value in self.unsupported)
        return [
            f"These numbers do not appear in ENGINE_OUTPUT: {figures}. "
            f"Rewrite using only numbers that appear there."
        ]


def _forms(base: Decimal) -> set[Decimal]:
    out = {base}
    out.update(round(base, places) for places in ROUNDINGS)

    # Percentage form only for fractions. Scaling every value by 100 would admit 2599
    # for a 25.99 unit cost, widening the allow-set into uselessness.
    if 0 < abs(base) <= 1:
        percent = base * 100
        out.add(percent)
        out.update(round(percent, places) for places in ROUNDINGS)
    return out


def variants(value: float) -> set[Decimal]:
    """A number and the forms a model might legitimately restate it in."""
    base = Decimal(str(value))
    out = _forms(base)

    # A negative engine figure is normally spoken as a magnitude with the direction in
    # words - "10.6% below the current price" for -10.57 - so the magnitude is admitted
    # too. This means the checker verifies numeric provenance, not direction: it would
    # accept "10.6% above" for a -10.57 delta. Stated as Assumption 8.
    if base < 0:
        out |= _forms(-base)
    return out


def allowed_numbers(engine: EngineOutput) -> set[Decimal]:
    raw: list[float] = []
    for result in engine.results:
        raw.append(result.recommended_price)
        raw.extend(result.inputs.values())

    raw.extend(engine.vs_current_pct.values())

    facts = engine.facts
    raw.extend(
        [
            facts.current_price,
            facts.unit_cost,
            facts.our_score,
            facts.competitor_avg_score,
            float(facts.periods_of_history),
        ]
    )

    allowed: set[Decimal] = set()
    for value in raw:
        allowed |= variants(value)
    return allowed


def extract_numbers(text: str) -> list[Decimal]:
    found = []
    for match in NUMBER_PATTERN.findall(text):
        found.append(Decimal(match.replace(",", "").replace(" ", "")))
    return found


def is_supported(candidate: Decimal, allowed: set[Decimal]) -> bool:
    for value in allowed:
        # Relative below 1.0 would make the tolerance vanish near zero, so the
        # floor keeps it at one cent for small numbers.
        tolerance = RELATIVE_TOLERANCE * max(Decimal(1), abs(value))
        if abs(candidate - value) <= tolerance:
            return True
    return False


def check(engine: EngineOutput, recommendation: Recommendation) -> GroundednessReport:
    allowed = allowed_numbers(engine)

    candidates: list[Decimal] = extract_numbers(recommendation.justification)
    for risk in recommendation.risks:
        candidates.extend(extract_numbers(risk))
    # cited_numbers is the model's own declaration. It is verified, not trusted.
    candidates.extend(Decimal(str(value)) for value in recommendation.cited_numbers)

    unsupported: list[Decimal] = []
    for candidate in candidates:
        if candidate in SAFE_LITERALS:
            continue
        if is_supported(candidate, allowed):
            continue
        if candidate not in unsupported:
            unsupported.append(candidate)

    return GroundednessReport(
        passed=not unsupported,
        unsupported=[float(value) for value in unsupported],
        allowed_count=len(allowed),
    )
