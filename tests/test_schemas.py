"""Tests for the LLM boundary.

These schemas are the contract the model is held to. What matters is that malformed
output is rejected here rather than reaching the UI, and that EngineOutput carries
every engine number into the prompt.
"""

import json

import pytest
from pydantic import ValidationError

from pricing_dss.pricing import competitor_based, cost_plus, dynamic, value_based
from pricing_dss.schemas import EngineOutput, ProductFacts, Recommendation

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

RESULTS = [
    cost_plus(unit_cost=25.99, markup_pct=0.35),
    competitor_based([74.0, 39.24, 39.24], position="match"),
    value_based(reference_price=39.24, our_score=4.0, competitor_avg_score=3.97),
    dynamic(base_price=39.24, demand=0.842, trailing_periods=15),
]


def valid_recommendation(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "recommended_method": "competitor_based",
        "recommended_price": 39.24,
        "justification": "Matching the category median keeps us competitive.",
        "risks": ["The anchor is close to our own price.", "Unit cost is a derived proxy."],
        "confidence": "medium",
        "cited_numbers": [39.24, 25.99],
    }
    payload.update(overrides)
    return payload


def test_accepts_a_well_formed_recommendation():
    rec = Recommendation(**valid_recommendation())
    assert rec.recommended_method == "competitor_based"
    assert rec.recommended_price == 39.24


def test_rejects_a_method_outside_the_four():
    with pytest.raises(ValidationError):
        Recommendation(**valid_recommendation(recommended_method="gut_feel"))


def test_rejects_a_confidence_outside_the_three_levels():
    with pytest.raises(ValidationError):
        Recommendation(**valid_recommendation(confidence="very high"))


def test_rejects_a_missing_field():
    payload = valid_recommendation()
    del payload["justification"]
    with pytest.raises(ValidationError):
        Recommendation(**payload)


def test_requires_at_least_two_risks():
    # A single risk is the model skimping; the prompt asks for two to four.
    with pytest.raises(ValidationError):
        Recommendation(**valid_recommendation(risks=["Only one."]))


def test_rejects_more_than_four_risks():
    with pytest.raises(ValidationError):
        Recommendation(**valid_recommendation(risks=["a", "b", "c", "d", "e"]))


def test_rejects_a_non_numeric_cited_number():
    with pytest.raises(ValidationError):
        Recommendation(**valid_recommendation(cited_numbers=["about thirty"]))


def test_engine_output_json_carries_every_method_and_its_inputs():
    payload = json.loads(EngineOutput(facts=FACTS, results=RESULTS).model_dump_json())

    assert [r["method"] for r in payload["results"]] == [
        "cost_plus",
        "competitor_based",
        "value_based",
        "dynamic",
    ]
    # The groundedness allow-set is built from these in P4, so an omission here
    # would silently shrink it.
    assert payload["results"][0]["inputs"]["unit_cost"] == 25.99
    assert payload["facts"]["cost_source"] == "proxy_v1"


def test_engine_output_exposes_the_candidate_prices_for_validation():
    output = EngineOutput(facts=FACTS, results=RESULTS)
    assert output.price_for("cost_plus") == 35.09
    assert output.price_for("dynamic") == RESULTS[3].recommended_price
    assert output.price_for("not_a_method") is None
