"""Deterministic pricing methods.

Every number the system reports originates here. Each function is pure:
floats in, PriceResult out, no database and no I/O. The LLM layer may read
these results but must never compute a price of its own.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Method = Literal["cost_plus", "competitor_based", "value_based", "dynamic"]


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
