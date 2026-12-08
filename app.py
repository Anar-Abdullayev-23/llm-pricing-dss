"""Streamlit entry point for the pricing DSS.

P2 scope: all four deterministic methods, compared side by side against the competitor
field. The LLM recommendation arrives in P3.

Database rows are converted to plain values inside each session block, so no ORM object is
read after its session closes and no session stays open while widgets render.
"""

from statistics import mean, median
from typing import cast

import pandas as pd
import streamlit as st

from pricing_dss.charts import METHOD_LABELS, competitor_comparison, method_comparison
from pricing_dss.config import MIN_PERIODS_FOR_DYNAMIC
from pricing_dss.database import get_session
from pricing_dss.pricing import (
    Position,
    PriceResult,
    competitor_based,
    cost_plus,
    demand_index,
    dynamic,
    value_based,
)
from pricing_dss.queries import (
    get_cost,
    get_latest_competitor_prices,
    get_product,
    get_sales_history,
    list_products,
)

st.set_page_config(page_title="SME Pricing DSS", layout="wide")


def is_dark() -> bool:
    try:
        return bool(st.context.theme.type == "dark")
    except Exception:
        return False


st.title("SME Pricing Decision Support System")
st.caption("The deterministic engine owns every number. The LLM layer arrives in P3.")

with get_session() as session:
    catalogue = [(p.product_id, p.category) for p in list_products(session)]

if not catalogue:
    st.error("No products found. Run: uv run python -m pricing_dss.load_data")
    st.stop()

labels = {f"{pid} - {category.replace('_', ' ')}": pid for pid, category in catalogue}
product_id = labels[st.selectbox("Product", labels.keys())]

with get_session() as session:
    product = get_product(session, product_id)
    category = product.category if product else ""
    our_score = product.latest_score if product else 0.0

    # Parallel typed lists rather than a dict of mixed value types, which collapses to
    # dict[str, object] and loses every float.
    rows = get_sales_history(session, product_id)
    periods = [h.period for h in rows]
    prices = [h.unit_price for h in rows]
    quantities = [h.qty for h in rows]

    competitor_rows = [
        (c.competitor, c.price, c.score) for c in get_latest_competitor_prices(session, product_id)
    ]

    cost_row = get_cost(session, product_id)
    proxy_cost = cost_row.unit_cost if cost_row else 0.0
    cost_source = cost_row.cost_source if cost_row else "none"
    assumed_margin = cost_row.assumed_margin if cost_row else 0.0
    freight_component = cost_row.freight_component if cost_row else 0.0

current_price = prices[-1]
dataset_competitor_prices = [price for _, price, _ in competitor_rows]
competitor_avg_score = mean([score for _, _, score in competitor_rows]) if competitor_rows else 0.0

# ---------------------------------------------------------------- inputs (sidebar)

st.sidebar.header("Inputs")

st.sidebar.subheader("Unit cost")
if cost_source == "proxy_v1":
    st.sidebar.caption(
        f"Proxy {proxy_cost:.2f} = median(price) x (1 - {assumed_margin:.2f}). "
        f"Freight {freight_component:.2f} is customer-paid and excluded."
    )
if st.sidebar.checkbox("Override unit cost"):
    unit_cost = st.sidebar.number_input("Unit cost", min_value=0.0, value=proxy_cost, step=1.0)
    cost_label = "your figure"
else:
    unit_cost = proxy_cost
    cost_label = "derived proxy"

st.sidebar.subheader("Competitor prices")
if st.sidebar.checkbox("Override competitor prices"):
    competitor_prices = [
        st.sidebar.number_input(
            f"Competitor {i}", min_value=0.01, value=float(price), step=1.0, key=f"comp_{i}"
        )
        for i, price in enumerate(dataset_competitor_prices, start=1)
    ]
    competitor_label = "your figures"
else:
    competitor_prices = dataset_competitor_prices
    competitor_label = "dataset category peers"

st.sidebar.subheader("Method parameters")
position = cast(
    Position,
    st.sidebar.radio("Competitor position", ["undercut", "match", "premium"], index=1),
)
delta_pct = st.sidebar.slider("Undercut / premium delta", 0.0, 0.5, 0.05, 0.01)
markup_pct = st.sidebar.slider("Cost-plus markup", 0.0, 2.0, 0.35, 0.05)
max_premium_pct = st.sidebar.slider("Value-based max premium", 0.0, 1.0, 0.20, 0.05)
sensitivity = st.sidebar.slider("Dynamic sensitivity", 0.0, 1.0, 0.15, 0.05)

# ---------------------------------------------------------------- engine

demand, trailing_periods = demand_index(quantities)

results: list[PriceResult] = [
    cost_plus(unit_cost=unit_cost, markup_pct=markup_pct),
    competitor_based(
        competitor_prices=competitor_prices,
        position=position,
        delta_pct=delta_pct,
        unit_cost=unit_cost,
        our_current_price=current_price,
    ),
    value_based(
        reference_price=median(competitor_prices) if competitor_prices else current_price,
        our_score=our_score,
        competitor_avg_score=competitor_avg_score,
        max_premium_pct=max_premium_pct,
        unit_cost=unit_cost,
    ),
    dynamic(
        base_price=current_price,
        demand=demand,
        trailing_periods=trailing_periods,
        sensitivity=sensitivity,
        unit_cost=unit_cost,
        min_periods=MIN_PERIODS_FOR_DYNAMIC,
    ),
]

# ---------------------------------------------------------------- output

left, right = st.columns([3, 2])

with left:
    st.subheader("Candidate prices")
    st.caption(
        f"{category.replace('_', ' ')} / current price {current_price:.2f} / "
        f"unit cost {unit_cost:.2f} ({cost_label}) / competitors: {competitor_label}"
    )
    st.plotly_chart(
        method_comparison(results, current_price=current_price, dark=is_dark()),
        width="stretch",
    )

with right:
    st.subheader("Competitor field")
    if competitor_prices:
        st.plotly_chart(
            competitor_comparison(
                our_price=current_price,
                competitor_prices=competitor_prices,
                anchor=median(competitor_prices),
                dark=is_dark(),
            ),
            width="stretch",
        )
    else:
        st.info("No competitor data for this product.")

st.subheader("Comparison")
table = pd.DataFrame(
    [
        {
            "Method": METHOD_LABELS.get(r.method, r.method),
            "Price": round(r.recommended_price, 2),
            "vs current": f"{(r.recommended_price / current_price - 1) * 100:+.1f}%"
            if current_price
            else "n/a",
            "Confidence": "low" if r.warnings else "ok",
            "Formula": r.formula,
        }
        for r in results
    ]
)
st.dataframe(table, hide_index=True, width="stretch")

flagged = [r for r in results if r.warnings]
if flagged:
    st.subheader("Warnings")
    for r in flagged:
        for warning in r.warnings:
            st.warning(f"**{METHOD_LABELS.get(r.method, r.method)}** - {warning}")

with st.expander("Assumptions behind these numbers"):
    for r in results:
        for assumption in r.assumptions:
            st.markdown(f"- **{METHOD_LABELS.get(r.method, r.method)}**: {assumption}")
    st.markdown("Full detail in `data/ASSUMPTIONS.md`.")

with st.expander("Engine inputs (every number the LLM layer will be allowed to cite)"):
    for r in results:
        st.markdown(f"**{METHOD_LABELS.get(r.method, r.method)}**")
        st.json(r.inputs, expanded=False)

with st.expander("Price and demand history"):
    st.line_chart(pd.Series(prices, index=periods, name="unit_price"))
    st.caption(
        f"{len(periods)} monthly periods, {periods[0]} to {periods[-1]}. "
        f"Demand index {demand:.3f} from a {trailing_periods}-period baseline."
    )
