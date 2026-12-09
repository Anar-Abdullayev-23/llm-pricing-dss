from collections.abc import Sequence

import pandas as pd
import pytest

from pricing_dss.load_data import (
    build_competitor_prices,
    build_costs,
    build_products,
    build_sales_history,
    read_raw,
)
from pricing_dss.schemas import EngineOutput, LlmCall, Recommendation


class FakeLLM:
    """Duck-typed stand-in for the real recommender. Never touches the network.

    This exists permanently, not only while the project lacks an API key: the suite must
    stay offline, deterministic and free (CLAUDE.md hard rule 2). Live calls belong in
    llm.py's __main__ block and in evaluation/run_eval.py.

    Hands back `responses` in order, repeating the last one once exhausted, and records
    the feedback it was given on each call so retry behaviour can be asserted.
    """

    def __init__(self, *responses: Recommendation, error: Exception | None = None) -> None:
        if not responses and error is None:
            raise ValueError("FakeLLM needs at least one response or an error")
        self.responses = list(responses)
        self.error = error
        self.feedback_seen: list[list[str]] = []

    def recommend(self, engine: EngineOutput, feedback: Sequence[str] | None = None) -> LlmCall:
        self.feedback_seen.append(list(feedback or []))
        if self.error is not None:
            raise self.error

        index = min(len(self.feedback_seen) - 1, len(self.responses) - 1)
        recommendation = self.responses[index]
        return LlmCall(
            recommendation=recommendation,
            prompt_tokens=100,
            completion_tokens=50,
            latency_ms=10,
            raw_json=recommendation.model_dump_json(),
        )

    @property
    def call_count(self) -> int:
        return len(self.feedback_seen)


@pytest.fixture(scope="session")
def raw() -> pd.DataFrame:
    return read_raw()


@pytest.fixture(scope="session")
def products(raw: pd.DataFrame) -> pd.DataFrame:
    return build_products(raw)


@pytest.fixture(scope="session")
def sales(raw: pd.DataFrame) -> pd.DataFrame:
    return build_sales_history(raw)


@pytest.fixture(scope="session")
def competitors(raw: pd.DataFrame) -> pd.DataFrame:
    return build_competitor_prices(raw)


@pytest.fixture(scope="session")
def costs(raw: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    return build_costs(raw, products)
