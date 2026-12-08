"""Plotly figures.

Deliberately free of Streamlit imports so these stay plain functions. Colours come
from a validated two-slot scheme: one data hue plus a neutral for context marks
(the emphasis pattern - nominal categories never get a value-ramp). Both modes pass
the lightness band, chroma floor, CVD separation (dE 15.9, target >=8), normal-vision
floor (dE 17.0+, floor >=15) and >=3:1 contrast against their own surface.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import plotly.graph_objects as go

from pricing_dss.pricing import PriceResult

METHOD_LABELS = {
    "cost_plus": "Cost-plus",
    "competitor_based": "Competitor",
    "value_based": "Value-based",
    "dynamic": "Dynamic",
}


@dataclass(frozen=True)
class Theme:
    data: str
    context: str
    muted: str
    grid: str


LIGHT = Theme(data="#2a78d6", context="#898781", muted="#52514e", grid="#e1e0d9")
DARK = Theme(data="#3987e5", context="#898781", muted="#c3c2b7", grid="#2c2c2a")


def _style(fig: go.Figure, theme: Theme, height: int) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=8, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family='system-ui, -apple-system, "Segoe UI", sans-serif',
            size=13,
            color=theme.muted,
        ),
        showlegend=False,
        bargap=0.35,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=theme.grid, ticks="")
    fig.update_yaxes(
        showgrid=True,
        gridcolor=theme.grid,
        gridwidth=1,
        zeroline=False,
        showline=False,
        ticks="",
    )
    return fig


def competitor_comparison(
    our_price: float,
    competitor_prices: Sequence[float],
    anchor: float,
    dark: bool = False,
) -> go.Figure:
    """Our price against the competitor field, with the median anchor marked."""
    theme = DARK if dark else LIGHT

    labels = [f"Comp {i}" for i in range(1, len(competitor_prices) + 1)] + ["You"]
    values = [*competitor_prices, our_price]
    colours = [theme.context] * len(competitor_prices) + [theme.data]

    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            marker=dict(color=colours, cornerradius=4),
            text=[f"{v:.2f}" for v in values],
            textposition="outside",
            textfont=dict(color=theme.muted),
            hovertemplate="%{x}: %{y:.2f}<extra></extra>",
        )
    )
    fig.add_hline(
        y=anchor,
        line=dict(color=theme.muted, width=1),
        annotation_text=f"median {anchor:.2f}",
        annotation_position="top left",
        annotation_font=dict(color=theme.muted, size=12),
    )
    fig.update_yaxes(title_text=None, rangemode="tozero")
    return _style(fig, theme, height=320)


def method_comparison(
    results: Sequence[PriceResult],
    current_price: float | None = None,
    dark: bool = False,
) -> go.Figure:
    """The four candidate prices side by side. One hue - these are peers, not a ranking."""
    theme = DARK if dark else LIGHT

    labels = [METHOD_LABELS.get(r.method, r.method) for r in results]
    values = [r.recommended_price for r in results]

    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            marker=dict(color=theme.data, cornerradius=4),
            text=[f"{v:.2f}" for v in values],
            textposition="outside",
            textfont=dict(color=theme.muted),
            hovertemplate="%{x}: %{y:.2f}<extra></extra>",
        )
    )
    if current_price is not None:
        fig.add_hline(
            y=current_price,
            line=dict(color=theme.muted, width=1),
            annotation_text=f"current {current_price:.2f}",
            annotation_position="top left",
            annotation_font=dict(color=theme.muted, size=12),
        )
    fig.update_yaxes(title_text=None, rangemode="tozero")
    return _style(fig, theme, height=320)
