"""Tests for the groundedness checker.

This is the thesis's central mechanism, so the table below is the specification: each
row is a number a model might write and whether the engine can account for it.

The checker is deliberately biased towards flagging. A false failure costs a retry and,
at worst, a withheld narrative with the deterministic table still on screen. A false
pass means an unverified figure is presented to a business owner as if the engine
produced it, which is the exact failure the thesis claims to prevent.
"""

from decimal import Decimal

import pytest

from pricing_dss.groundedness import (
    SAFE_LITERALS,
    allowed_numbers,
    check,
    extract_numbers,
)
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

ENGINE = EngineOutput(
    facts=FACTS,
    results=[
        cost_plus(unit_cost=25.99, markup_pct=0.35),
        competitor_based([74.0, 39.24, 39.24], position="match"),
        value_based(reference_price=39.24, our_score=4.0, competitor_avg_score=3.97),
        dynamic(base_price=39.24, demand=0.842, trailing_periods=15),
    ],
)


def recommendation(justification: str, risks: list[str], cited: list[float]) -> Recommendation:
    return Recommendation(
        recommended_method="cost_plus",
        recommended_price=35.09,
        justification=justification,
        risks=risks,
        confidence="medium",
        cited_numbers=cited,
    )


# ----------------------------------------------------------------- extraction


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Set the price at 35.09.", ["35.09"]),
        ("A 35% markup on cost.", ["35"]),
        ("Revenue of 1,234.56 last month.", ["1234.56"]),
        ("Revenue of 1 234 last month.", ["1234"]),
        ("A drop of -2.4 percent.", ["-2.4"]),
        ("Two figures: 35.09 and 39.24.", ["35.09", "39.24"]),
        ("No numbers at all here.", []),
        ("Prices 35.09, 39.24 and 38.31.", ["35.09", "39.24", "38.31"]),
    ],
)
def test_extraction_handles_the_formats_a_model_actually_writes(text, expected):
    assert [str(n) for n in extract_numbers(text)] == expected


def test_extraction_does_not_glue_a_list_of_small_integers_together():
    # "1, 2" must not read as the thousands-separated 1,234 pattern.
    assert [str(n) for n in extract_numbers("Methods 1, 2 and 3 apply.")] == ["1", "2", "3"]


# ----------------------------------------------------------------- allow-set


def allows(value: str) -> bool:
    """Numeric membership, which is how is_supported compares.

    Not string membership: Decimal("16.0") and Decimal("16") are equal and hash alike,
    so the set keeps only the form inserted first. Asserting on str() would test the
    insertion order of a set rather than what the checker accepts.
    """
    return Decimal(value) in allowed_numbers(ENGINE)


def test_the_allow_set_contains_every_engine_price():
    for result in ENGINE.results:
        assert allows(str(result.recommended_price)), result.method


def test_the_allow_set_contains_roundings_of_each_price():
    # 35.09 should be citable as 35.09, 35.1 or 35.
    assert allows("35.09")
    assert allows("35.1")
    assert allows("35")


def test_the_allow_set_contains_the_percentage_form_of_a_fraction():
    assert allows("20"), "max_premium_pct 0.20 must be citable as 20%"
    assert allows("5"), "delta_pct 0.05 must be citable as 5%"


def test_the_allow_set_does_not_inflate_whole_numbers_into_percentages():
    # 25.99 x 100 = 2599 is not a number the engine produced. Admitting the
    # percentage form of every value would widen the allow-set into uselessness.
    assert not allows("2599")
    assert not allows("3970"), "a 3.97 score must not become 3970"


def test_the_allow_set_includes_product_facts():
    assert allows("16"), "periods_of_history must be citable"
    assert allows("3.97"), "competitor_avg_score must be citable"


# ----------------------------------------------------------------- check


def test_a_narrative_citing_only_engine_numbers_passes():
    report = check(
        ENGINE,
        recommendation(
            "A 35% markup on the 25.99 unit cost gives 35.09.",
            ["The 25.99 cost is a derived proxy.", "Competitors sit at 39.24."],
            [35.09, 25.99, 0.35],
        ),
    )
    assert report.passed
    assert report.unsupported == []
    assert report.allowed_count > 0


def test_an_invented_number_in_the_justification_is_caught():
    report = check(
        ENGINE,
        recommendation(
            "The optimal price is 41.00 based on the data.",
            ["Cost is a proxy.", "Competitors vary."],
            [35.09],
        ),
    )
    assert not report.passed
    assert 41.0 in report.unsupported


def test_an_invented_number_hiding_in_the_risks_is_caught():
    # Risks are prose too. Checking only the justification would leave a hole.
    report = check(
        ENGINE,
        recommendation(
            "A 35% markup gives 35.09.",
            ["Margins could fall to 12.75 per unit.", "Cost is a proxy."],
            [35.09],
        ),
    )
    assert not report.passed
    assert 12.75 in report.unsupported


def test_an_invented_number_declared_only_in_cited_numbers_is_caught():
    # cited_numbers is the model's own declaration and is checked, not trusted.
    report = check(
        ENGINE,
        recommendation(
            "Cost-plus is the safest choice here.",
            ["Cost is a proxy.", "Competitors vary."],
            [999.99],
        ),
    )
    assert not report.passed
    assert 999.99 in report.unsupported


def test_rhetorical_integers_are_never_flagged():
    report = check(
        ENGINE,
        recommendation(
            "Of the 4 methods, 2 are viable; 100% of them rest on a proxy cost.",
            ["There are 3 competitors.", "Only 1 method clears the floor."],
            [],
        ),
    )
    assert report.passed, f"safe literals leaked through: {report.unsupported}"


def test_the_documented_safe_literals_are_exactly_what_the_thesis_claims():
    assert {int(v) for v in SAFE_LITERALS} == {0, 1, 2, 3, 100}


def test_a_number_just_inside_tolerance_passes():
    # 35.09 restated as 35.09 + 0.3% is rounding, not invention.
    report = check(
        ENGINE,
        recommendation("The price is 35.19.", ["a", "b"], []),
    )
    assert report.passed


def test_a_number_just_outside_tolerance_is_flagged():
    report = check(
        ENGINE,
        recommendation("The price is 36.50.", ["a", "b"], []),
    )
    assert not report.passed
    assert 36.5 in report.unsupported


def test_every_unsupported_number_is_reported_not_just_the_first():
    report = check(
        ENGINE,
        recommendation(
            "Prices of 41.00 and 52.00 look right.",
            ["A margin of 71.50.", "Cost is a proxy."],
            [],
        ),
    )
    assert sorted(report.unsupported) == [41.0, 52.0, 71.5]


def test_a_failing_report_names_the_numbers_in_its_problems():
    report = check(ENGINE, recommendation("Charge 41.00.", ["a", "b"], []))
    problems = report.problems()
    assert len(problems) == 1
    assert "41" in problems[0]


def test_a_passing_report_has_no_problems():
    report = check(ENGINE, recommendation("Charge 35.09.", ["a", "b"], []))
    assert report.problems() == []


# ----------------------------------------------------------------- derived deltas


def test_a_percentage_change_against_the_current_price_is_citable():
    """The engine computes "vs current" for the comparison table, so the model may
    quote it. Without this the checker would flag the most natural sentence a pricing
    adviser writes - "about 10.6% below your current price" - as an invention, and the
    alternative (the model working it out itself) is the arithmetic hard rule 1 forbids.
    """
    engine = ENGINE.model_copy(update={"vs_current_pct": {"cost_plus": -10.57}})
    assert Decimal("-10.57") in allowed_numbers(engine)
    assert Decimal("-10.6") in allowed_numbers(engine), "a 1dp restatement must pass"

    report = check(
        engine,
        recommendation("Cost-plus sits 10.6% below the current price.", ["a", "b"], []),
    )
    assert report.passed, report.unsupported


def test_an_uncomputed_percentage_is_still_flagged():
    # Only the deltas the engine actually computed are citable.
    engine = ENGINE.model_copy(update={"vs_current_pct": {"cost_plus": -10.57}})
    report = check(engine, recommendation("This is 47.3% below current.", ["a", "b"], []))
    assert not report.passed
    assert 47.3 in report.unsupported


def test_the_checker_verifies_provenance_not_direction():
    """A documented limitation, asserted so it stays visible (ASSUMPTIONS.md #8).

    The magnitude of a signed engine figure is admitted, because prose carries the sign
    in words. A model that writes "above" where the engine means "below" therefore
    passes: this is a numeric provenance check, not a semantic one.
    """
    engine = ENGINE.model_copy(update={"vs_current_pct": {"cost_plus": -10.57}})
    wrong_direction = check(
        engine,
        recommendation("Cost-plus sits 10.6% above the current price.", ["a", "b"], []),
    )
    assert wrong_direction.passed, "known limitation: direction is not checked"
