"""Deterministic pricing methods.

Every number the system reports originates here. Each function is pure:
floats in, PriceResult out, no database and no I/O. The LLM layer may read
these results but must never compute a price of its own.
"""

from collections.abc import Sequence
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict

Method = Literal["cost_plus", "competitor_based", "value_based", "dynamic"]
Position = Literal["undercut", "match", "premium"]

MAX_SCORE = 5.0
DEMAND_WINDOW = 12
# An anchor this close to our own price makes competitor-based pricing circular.
CIRCULARITY_TOLERANCE = 0.01


class PriceResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    method: Method
    recommended_price: float
    inputs: dict[str, float]
    formula: str
    assumptions: list[str] = []
    warnings: list[str] = []


def floor_guard(price: float, unit_cost: float | None, min_margin_pct: float = 0.0) -> list[str]:
    if unit_cost is None:
        return []
    floor = unit_cost * (1 + min_margin_pct)
    if price < floor:
        return [f"Price {price:.2f} is below the cost floor {floor:.2f}."]
    return []


def cost_plus(unit_cost: float, markup_pct: float) -> PriceResult:
    if unit_cost < 0:
        raise ValueError("unit_cost must not be negative")
    if markup_pct < 0:
        raise ValueError("markup_pct must not be negative")

    price = round(unit_cost * (1 + markup_pct), 2)
    return PriceResult(
        method="cost_plus",
        recommended_price=price,
        inputs={"unit_cost": unit_cost, "markup_pct": markup_pct},
        formula=f"{unit_cost:.2f} x (1 + {markup_pct:.2f}) = {price:.2f}",
        assumptions=["Markup is applied to unit cost and ignores competitor positioning."],
        warnings=floor_guard(price, unit_cost),
    )


def competitor_based(
    competitor_prices: Sequence[float],
    position: Position,
    delta_pct: float = 0.05,
    unit_cost: float | None = None,
    our_current_price: float | None = None,
) -> PriceResult:
    if not competitor_prices:
        raise ValueError("competitor_prices must not be empty")
    if delta_pct < 0:
        raise ValueError("delta_pct must not be negative")

    anchor = median(competitor_prices)
    multiplier = {"undercut": 1 - delta_pct, "match": 1.0, "premium": 1 + delta_pct}[position]
    price = round(anchor * multiplier, 2)

    inputs = {
        "competitor_anchor_median": anchor,
        "delta_pct": delta_pct,
        "competitor_count": float(len(competitor_prices)),
        "competitor_min": min(competitor_prices),
        "competitor_max": max(competitor_prices),
    }
    for i, value in enumerate(competitor_prices, start=1):
        inputs[f"competitor_price_{i}"] = value
    if unit_cost is not None:
        inputs["unit_cost"] = unit_cost

    warnings = floor_guard(price, unit_cost)
    assumptions = [
        "In this dataset the competitor columns are prices of other products in the same "
        "category, not rival listings for the same product (ASSUMPTIONS.md #6).",
    ]

    if our_current_price is not None:
        inputs["our_current_price"] = our_current_price
        distinct = sum(1 for value in competitor_prices if abs(value - our_current_price) > 1e-9)
        inputs["competitors_distinct_from_ours"] = float(distinct)

        if distinct == 0:
            warnings.append(
                "Every competitor price equals our own price, so this method cannot "
                "distinguish us from the market."
            )
        elif abs(anchor - our_current_price) <= CIRCULARITY_TOLERANCE * our_current_price:
            warnings.append(
                f"The competitor anchor {anchor:.2f} is within 1% of our own price "
                f"{our_current_price:.2f}, so this recommendation is close to circular."
            )

    return PriceResult(
        method="competitor_based",
        recommended_price=price,
        inputs=inputs,
        formula=f"median({anchor:.2f}) x {multiplier:.2f} ({position}) = {price:.2f}",
        assumptions=assumptions,
        warnings=warnings,
    )


def value_based(
    reference_price: float,
    our_score: float,
    competitor_avg_score: float,
    max_premium_pct: float = 0.20,
    unit_cost: float | None = None,
) -> PriceResult:
    if reference_price < 0:
        raise ValueError("reference_price must not be negative")
    if max_premium_pct < 0:
        raise ValueError("max_premium_pct must not be negative")

    score_gap = our_score - competitor_avg_score
    # Scores run 0-5, so the gap divided by MAX_SCORE is the fraction of the whole scale.
    quality_factor = max(-1.0, min(1.0, score_gap / MAX_SCORE))
    price = round(reference_price * (1 + quality_factor * max_premium_pct), 2)

    inputs = {
        "reference_price": reference_price,
        "our_score": our_score,
        "competitor_avg_score": competitor_avg_score,
        "score_gap": score_gap,
        "quality_factor": quality_factor,
        "max_premium_pct": max_premium_pct,
    }
    if unit_cost is not None:
        inputs["unit_cost"] = unit_cost

    return PriceResult(
        method="value_based",
        recommended_price=price,
        inputs=inputs,
        formula=(
            f"{reference_price:.2f} x (1 + {quality_factor:.3f} x {max_premium_pct:.2f}) "
            f"= {price:.2f}"
        ),
        assumptions=[
            "Review scores are a perceived-quality proxy, not willingness to pay. True "
            "value-based pricing needs elasticity data this dataset lacks "
            "(ASSUMPTIONS.md #2).",
        ],
        warnings=floor_guard(price, unit_cost),
    )


def demand_index(quantities: Sequence[int], window: int = DEMAND_WINDOW) -> tuple[float, int]:
    """Latest quantity against the median of the periods before it.

    `quantities` runs oldest to newest. Returns the index and how many periods the
    baseline actually used, which is rarely the full window in this dataset
    (ASSUMPTIONS.md #5). An index of 1.0 means demand matches its own baseline.
    """
    if len(quantities) < 2:
        return 1.0, 0

    baseline_window = quantities[-(window + 1) : -1]
    baseline = median(baseline_window)
    if baseline == 0:
        return 1.0, len(baseline_window)
    return quantities[-1] / baseline, len(baseline_window)


def dynamic(
    base_price: float,
    demand: float,
    trailing_periods: int,
    sensitivity: float = 0.15,
    bounds: tuple[float, float] = (0.9, 1.1),
    unit_cost: float | None = None,
    min_periods: int = 3,
) -> PriceResult:
    if base_price < 0:
        raise ValueError("base_price must not be negative")
    if sensitivity < 0:
        raise ValueError("sensitivity must not be negative")
    low, high = bounds
    if low > high:
        raise ValueError("bounds must be (low, high)")

    unclamped = base_price * (1 + sensitivity * (demand - 1))
    price = round(max(base_price * low, min(base_price * high, unclamped)), 2)

    inputs = {
        "base_price": base_price,
        "demand_index": demand,
        "sensitivity": sensitivity,
        "bound_low": low,
        "bound_high": high,
        "trailing_periods": float(trailing_periods),
    }
    if unit_cost is not None:
        inputs["unit_cost"] = unit_cost

    warnings = floor_guard(price, unit_cost)
    if trailing_periods < min_periods:
        warnings.append(
            f"Demand baseline uses only {trailing_periods} period(s); below {min_periods} "
            f"the index is noise rather than signal. Treat as low confidence."
        )
    if abs(unclamped - price) > 0.01:
        warnings.append(
            f"Price was clamped to the {low:.2f}-{high:.2f} band (unclamped {unclamped:.2f})."
        )

    return PriceResult(
        method="dynamic",
        recommended_price=price,
        inputs=inputs,
        formula=(
            f"{base_price:.2f} x (1 + {sensitivity:.2f} x ({demand:.3f} - 1)) "
            f"clamped to [{base_price * low:.2f}, {base_price * high:.2f}] = {price:.2f}"
        ),
        assumptions=[
            f"Demand index is the latest quantity against the median of the previous "
            f"{trailing_periods} period(s). Inventory pressure is not modelled because the "
            f"dataset has no stock data (ASSUMPTIONS.md #3, #5).",
        ],
        warnings=warnings,
    )
