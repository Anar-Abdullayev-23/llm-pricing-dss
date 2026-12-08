import pytest
from pydantic import ValidationError

from pricing_dss.pricing import cost_plus, floor_guard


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
