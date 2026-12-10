"""Configuration: paths, environment variables, and the cost-proxy margins."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_CSV = DATA_DIR / "raw" / "retail_price.csv"

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'pricing.db'}")
MODEL_ID = os.getenv("MODEL_ID", "claude-haiku-4-5")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# One attempt plus at most one corrective retry. A hard ceiling rather than a loop:
# a model that cannot cite engine numbers twice will not manage it on a third try, and
# an unbounded retry would bill for the privilege.
MAX_LLM_CALLS_PER_REPORT = 2

# Prices within this much of an engine figure count as the same number, so a model
# restating 35.09 as 35.1 is not treated as an invention.
PRICE_TOLERANCE = 0.01

# Assumed gross margin used to derive a unit cost the dataset does not contain.
# See data/ASSUMPTIONS.md. These are PLACEHOLDERS: every category currently carries the
# same figure, so a per-category claim would be unfounded. Replace with sourced values.
DEFAULT_MARGIN = 0.35
CATEGORY_MARGINS: dict[str, float] = {
    "bed_bath_table": 0.35,
    "computers_accessories": 0.35,
    "consoles_games": 0.35,
    "cool_stuff": 0.35,
    "furniture_decor": 0.35,
    "garden_tools": 0.35,
    "health_beauty": 0.35,
    "perfumery": 0.35,
    "watches_gifts": 0.35,
}

# USD per million tokens, (input, output). Published Anthropic rates, checked 2026-12-10.
# Used only by the evaluation harness, to turn the token counts on every llm_runs row
# into the cost-per-recommendation figure O6 asks for. A model missing from this table
# yields no cost rather than a wrong one.
MODEL_PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-5-5": (4.00, 20.00),
}


def cost_usd(model_id: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """What one call cost, or None when the model's rate is not on file."""
    rates = MODEL_PRICES_PER_MTOK.get(model_id)
    if rates is None:
        return None
    input_rate, output_rate = rates
    return (prompt_tokens * input_rate + completion_tokens * output_rate) / 1_000_000


# Below this many periods a demand index is noise rather than signal (ASSUMPTIONS.md #5).
MIN_PERIODS_FOR_DYNAMIC = 3


def margin_for(category: str) -> float:
    return CATEGORY_MARGINS.get(category, DEFAULT_MARGIN)
