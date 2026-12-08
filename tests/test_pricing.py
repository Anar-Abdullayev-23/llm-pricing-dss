import pytest
from pydantic import ValidationError

from pricing_dss.pricing import (
    competitor_based,
    cost_plus,
    demand_index,
    dynamic,
    floor_guard,
    value_based,
)


def test_cost_plus_hand_computed():
    result = cost_plus(unit_cost=40.0, markup_pct=0.35)
    assert result.recommended_price == 54.0
    assert result.method == "cost_plus"
    assert result.inputs == {"unit_cost": 40.0, "markup_pct": 0.35}


def test_cost_plus_zero_markup_returns_cost():
    assert cost_plus(unit_cost=12.5, markup_pct=0.0).recommended_price == 12.5


def test_cost_plus_zero_cost_is_allowed():
    assert cost_plus(unit_cost=0.0, markup_pct=0.5).recommended_price == 0.0


def test_cost_plus_rejects_negative_markup():
    with pytest.raises(ValueError):
        cost_plus(unit_cost=10.0, markup_pct=-0.1)


def test_cost_plus_rejects_negative_cost():
    with pytest.raises(ValueError):
        cost_plus(unit_cost=-1.0, markup_pct=0.2)


def test_cost_plus_result_is_immutable():
    result = cost_plus(unit_cost=10.0, markup_pct=0.2)
    with pytest.raises(ValidationError):
        result.recommended_price = 999.0


def test_floor_guard_warns_below_cost():
    assert floor_guard(price=9.0, unit_cost=10.0) != []


def test_floor_guard_silent_at_or_above_cost():
    assert floor_guard(price=10.0, unit_cost=10.0) == []


def test_floor_guard_silent_without_cost():
    assert floor_guard(price=1.0, unit_cost=None) == []


# ----------------------------------------------------------------- competitor_based


def test_competitor_based_match_uses_the_median():
    result = competitor_based([80.0, 100.0, 150.0], position="match")
    assert result.recommended_price == 100.0
    assert result.inputs["competitor_anchor_median"] == 100.0


def test_competitor_based_undercut_and_premium_are_symmetric():
    under = competitor_based([100.0, 100.0, 100.0], position="undercut", delta_pct=0.10)
    over = competitor_based([100.0, 100.0, 100.0], position="premium", delta_pct=0.10)
    assert under.recommended_price == 90.0
    assert over.recommended_price == 110.0


def test_competitor_based_median_of_even_count():
    assert competitor_based([10.0, 20.0], position="match").recommended_price == 15.0


def test_competitor_based_rejects_empty_list():
    with pytest.raises(ValueError):
        competitor_based([], position="match")


def test_competitor_based_rejects_negative_delta():
    with pytest.raises(ValueError):
        competitor_based([10.0], position="undercut", delta_pct=-0.1)


def test_competitor_based_records_every_competitor_price():
    result = competitor_based([10.0, 20.0, 30.0], position="match")
    assert result.inputs["competitor_price_1"] == 10.0
    assert result.inputs["competitor_price_3"] == 30.0
    assert result.inputs["competitor_count"] == 3
    assert result.inputs["competitor_min"] == 10.0
    assert result.inputs["competitor_max"] == 30.0


def test_competitor_based_warns_when_all_competitors_match_our_price():
    # Assumption 6: true for 16.4% of rows in this dataset.
    result = competitor_based([50.0, 50.0, 50.0], position="match", our_current_price=50.0)
    assert result.inputs["competitors_distinct_from_ours"] == 0
    assert any("cannot" in w for w in result.warnings)


def test_competitor_based_warns_when_anchor_is_circular():
    # Anchor within 1% of our own price: uninformative even if some prices differ.
    result = competitor_based([10.0, 100.0, 300.0], position="match", our_current_price=100.5)
    assert result.inputs["competitors_distinct_from_ours"] == 3
    assert any("circular" in w for w in result.warnings)


def test_competitor_based_silent_when_anchor_is_genuinely_different():
    result = competitor_based([200.0, 210.0, 220.0], position="match", our_current_price=100.0)
    assert result.inputs["competitors_distinct_from_ours"] == 3
    assert result.warnings == []


def test_competitor_based_flags_price_below_cost():
    result = competitor_based([10.0, 10.0, 10.0], position="match", unit_cost=50.0)
    assert any("cost floor" in w for w in result.warnings)


# ----------------------------------------------------------------- value_based


def test_value_based_equal_scores_returns_reference_price():
    result = value_based(reference_price=100.0, our_score=4.0, competitor_avg_score=4.0)
    assert result.recommended_price == 100.0
    assert result.inputs["quality_factor"] == 0.0


def test_value_based_higher_score_earns_a_premium():
    # gap 1.0 / 5 = 0.2 quality factor, x 0.20 max premium = +4%
    result = value_based(
        reference_price=100.0, our_score=5.0, competitor_avg_score=4.0, max_premium_pct=0.20
    )
    assert result.recommended_price == 104.0


def test_value_based_lower_score_takes_a_discount():
    result = value_based(
        reference_price=100.0, our_score=3.0, competitor_avg_score=4.0, max_premium_pct=0.20
    )
    assert result.recommended_price == 96.0


def test_value_based_quality_factor_is_clamped():
    # A 5-point gap would be factor 1.0; anything beyond must not exceed the cap.
    result = value_based(reference_price=100.0, our_score=5.0, competitor_avg_score=0.0)
    assert result.inputs["quality_factor"] == 1.0
    assert result.recommended_price == 120.0


def test_value_based_rejects_negative_inputs():
    with pytest.raises(ValueError):
        value_based(reference_price=-1.0, our_score=4.0, competitor_avg_score=4.0)
    with pytest.raises(ValueError):
        value_based(
            reference_price=100.0, our_score=4.0, competitor_avg_score=4.0, max_premium_pct=-0.1
        )


# ----------------------------------------------------------------- demand_index


def test_demand_index_flat_history_is_one():
    index, periods = demand_index([10, 10, 10, 10])
    assert index == 1.0
    assert periods == 3


def test_demand_index_detects_a_spike():
    index, periods = demand_index([10, 10, 10, 20])
    assert index == 2.0
    assert periods == 3


def test_demand_index_window_is_capped():
    index, periods = demand_index([5] * 30, window=12)
    assert periods == 12


def test_demand_index_excludes_the_latest_period_from_its_own_baseline():
    # Baseline is the periods BEFORE the latest, so a spike is not self-damped.
    index, periods = demand_index([4, 4, 100])
    assert periods == 2
    assert index == 25.0


def test_demand_index_handles_too_little_history():
    assert demand_index([7]) == (1.0, 0)
    assert demand_index([]) == (1.0, 0)


def test_demand_index_survives_a_zero_baseline():
    index, periods = demand_index([0, 0, 5])
    assert index == 1.0
    assert periods == 2


# ----------------------------------------------------------------- dynamic


def test_dynamic_neutral_demand_returns_base_price():
    result = dynamic(base_price=100.0, demand=1.0, trailing_periods=12)
    assert result.recommended_price == 100.0
    assert result.warnings == []


def test_dynamic_raises_price_on_rising_demand():
    # 1 + 0.15 * (1.5 - 1) = 1.075
    result = dynamic(base_price=100.0, demand=1.5, trailing_periods=12, sensitivity=0.15)
    assert result.recommended_price == 107.5


def test_dynamic_lowers_price_on_falling_demand():
    result = dynamic(base_price=100.0, demand=0.5, trailing_periods=12, sensitivity=0.15)
    assert result.recommended_price == 92.5


def test_dynamic_clamps_to_the_band_and_says_so():
    result = dynamic(base_price=100.0, demand=25.0, trailing_periods=12, sensitivity=0.15)
    assert result.recommended_price == 110.0
    assert any("clamped" in w for w in result.warnings)


def test_dynamic_warns_on_a_thin_baseline():
    # Assumption 5: 19 of 52 products cannot fill the 12-period window.
    result = dynamic(base_price=100.0, demand=1.2, trailing_periods=2, min_periods=3)
    assert result.inputs["trailing_periods"] == 2
    assert any("low confidence" in w for w in result.warnings)


def test_dynamic_records_the_band():
    result = dynamic(base_price=100.0, demand=1.0, trailing_periods=5, bounds=(0.8, 1.25))
    assert result.inputs["bound_low"] == 0.8
    assert result.inputs["bound_high"] == 1.25


def test_dynamic_rejects_invalid_arguments():
    with pytest.raises(ValueError):
        dynamic(base_price=-1.0, demand=1.0, trailing_periods=5)
    with pytest.raises(ValueError):
        dynamic(base_price=100.0, demand=1.0, trailing_periods=5, sensitivity=-0.1)
    with pytest.raises(ValueError):
        dynamic(base_price=100.0, demand=1.0, trailing_periods=5, bounds=(1.2, 0.8))


# ----------------------------------------------------------------- cross-method


@pytest.mark.parametrize(
    "result",
    [
        cost_plus(unit_cost=40.0, markup_pct=0.35),
        competitor_based([80.0, 100.0, 120.0], position="match", our_current_price=90.0),
        value_based(reference_price=100.0, our_score=4.5, competitor_avg_score=4.0),
        dynamic(base_price=100.0, demand=1.2, trailing_periods=8),
    ],
)
def test_every_method_reports_its_own_price_and_inputs(result):
    # P4's groundedness check builds its allow-set from inputs; an omission here
    # would make a legitimate LLM citation look fabricated.
    assert result.recommended_price > 0
    assert result.inputs
    assert f"{result.recommended_price:.2f}" in result.formula
    assert result.assumptions


@pytest.mark.parametrize(
    "result",
    [
        cost_plus(unit_cost=40.0, markup_pct=0.35),
        competitor_based([80.0, 100.0, 120.0], position="match"),
        value_based(reference_price=100.0, our_score=4.5, competitor_avg_score=4.0),
        dynamic(base_price=100.0, demand=1.2, trailing_periods=8),
    ],
)
def test_every_result_is_immutable(result):
    with pytest.raises(ValidationError):
        result.recommended_price = 1.0
