"""The LLM boundary.

EngineOutput is everything the model is allowed to see. Recommendation is everything it
is allowed to return. The model selects one of the four prices the engine already
computed; it never contributes a number of its own.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pricing_dss.pricing import Method, PriceResult

Confidence = Literal["low", "medium", "high"]


class ProductFacts(BaseModel):
    model_config = ConfigDict(frozen=True)

    product_id: str
    category: str
    current_price: float
    unit_cost: float
    # 'proxy_v1' or 'user_override'. The prompt requires any cost-derived claim to
    # carry this label (CLAUDE.md hard rule 3).
    cost_source: str
    our_score: float
    competitor_avg_score: float
    periods_of_history: int


class EngineOutput(BaseModel):
    model_config = ConfigDict(frozen=True)

    facts: ProductFacts
    results: list[PriceResult]
    # Percentage change from the current price, per method. The engine owns this number
    # because the model is forbidden to compute it, and the comparison table already
    # shows it. Keyed by method name.
    vs_current_pct: dict[Method, float] = {}

    def price_for(self, method: str) -> float | None:
        for result in self.results:
            if result.method == method:
                return result.recommended_price
        return None


class Recommendation(BaseModel):
    recommended_method: Method
    recommended_price: float
    justification: str
    risks: list[str] = Field(min_length=2, max_length=4)
    confidence: Confidence
    cited_numbers: list[float]


@dataclass(frozen=True)
class LlmCall:
    """One round trip. Lives here rather than in llm.py so the test suite can build one
    without importing the Anthropic SDK."""

    recommendation: Recommendation
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    raw_json: str
