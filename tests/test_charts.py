"""Tests for the chart-building logic, not for Plotly itself.

What is worth asserting is the encoding decisions: which mark gets the data hue, that
nominal categories get one colour rather than a value-ramp, and that the dark variant
actually swaps. Layout and rendering stay in the README manual checklist.
"""

import plotly.graph_objects as go

from pricing_dss.charts import DARK, LIGHT, competitor_comparison, method_comparison
from pricing_dss.pricing import competitor_based, cost_plus, dynamic, value_based

RESULTS = [
    cost_plus(unit_cost=25.99, markup_pct=0.35),
    competitor_based([74.0, 39.24, 39.24], position="match"),
    value_based(reference_price=39.24, our_score=4.0, competitor_avg_score=3.97),
    dynamic(base_price=39.24, demand=0.842, trailing_periods=15),
]


def test_competitor_chart_emphasises_us_and_greys_the_field():
    fig = competitor_comparison(our_price=39.24, competitor_prices=[74.0, 50.0], anchor=62.0)
    colours = list(fig.data[0].marker.color)
    assert colours == [LIGHT.context, LIGHT.context, LIGHT.data]
    assert list(fig.data[0].x) == ["Comp 1", "Comp 2", "You"]


def test_competitor_chart_marks_the_median_anchor():
    fig = competitor_comparison(our_price=39.24, competitor_prices=[74.0, 50.0], anchor=62.0)
    assert len(fig.layout.shapes) == 1
    assert "62.00" in fig.layout.annotations[0].text


def test_method_chart_uses_one_hue_for_nominal_categories():
    # A value-ramp here would double-encode bar length as colour.
    fig = method_comparison(RESULTS)
    assert fig.data[0].marker.color == LIGHT.data
    assert list(fig.data[0].y) == [r.recommended_price for r in RESULTS]


def test_method_chart_labels_every_bar_with_its_price():
    fig = method_comparison(RESULTS)
    assert list(fig.data[0].text) == [f"{r.recommended_price:.2f}" for r in RESULTS]


def test_method_chart_marks_the_current_price_only_when_given():
    assert len(method_comparison(RESULTS, current_price=39.24).layout.shapes) == 1
    assert len(method_comparison(RESULTS).layout.shapes) == 0


def test_charts_hide_the_legend_for_a_single_series():
    assert method_comparison(RESULTS).layout.showlegend is False
    assert competitor_comparison(1.0, [2.0], 2.0).layout.showlegend is False


def test_dark_variant_swaps_the_palette():
    light = method_comparison(RESULTS, dark=False)
    dark = method_comparison(RESULTS, dark=True)
    assert light.data[0].marker.color == LIGHT.data
    assert dark.data[0].marker.color == DARK.data
    assert light.layout.yaxis.gridcolor != dark.layout.yaxis.gridcolor


def test_charts_are_figures_with_transparent_surfaces():
    for fig in (method_comparison(RESULTS), competitor_comparison(1.0, [2.0, 3.0], 2.5)):
        assert isinstance(fig, go.Figure)
        assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
