"""Streamlit entry point for the pricing DSS.

P1 scope: real products from the database, price history, and cost-plus on the derived cost
proxy. The remaining three pricing methods arrive in P2, the LLM recommendation in P3.

Database rows are converted to plain values inside each session block, so no ORM object is
read after its session closes and no session stays open while widgets render.
"""

import pandas as pd
import streamlit as st

from pricing_dss.database import get_session
from pricing_dss.pricing import cost_plus
from pricing_dss.queries import get_cost, get_sales_history, list_products

st.set_page_config(page_title="SME Pricing DSS", layout="centered")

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
    history = [
        {"period": h.period, "unit_price": h.unit_price, "qty": h.qty}
        for h in get_sales_history(session, product_id)
    ]
    cost_row = get_cost(session, product_id)
    cost = (
        None
        if cost_row is None
        else {
            "unit_cost": cost_row.unit_cost,
            "source": cost_row.cost_source,
            "margin": cost_row.assumed_margin,
            "freight": cost_row.freight_component,
        }
    )

st.subheader("Price history")
frame = pd.DataFrame(history).set_index("period")
st.line_chart(frame["unit_price"])
st.caption(
    f"{len(history)} monthly periods, {history[0]['period']} to {history[-1]['period']}. "
    f"Median price {frame['unit_price'].median():.2f}."
)

st.subheader("Cost")
proxy_cost = cost["unit_cost"] if cost else 0.0

if cost and cost["source"] == "proxy_v1":
    st.warning(
        f"**Derived proxy** - this dataset has no cost column. Unit cost {proxy_cost:.2f} is "
        f"median(price) x (1 - {cost['margin']:.2f}). Freight ({cost['freight']:.2f}) is "
        f"customer-paid and excluded. Because this is a fixed fraction of price it carries no "
        f"independent cost information - override it below to use a real figure. "
        f"See data/ASSUMPTIONS.md.",
        icon="⚠️",
    )

if st.checkbox("Enter my own unit cost instead"):
    unit_cost = st.number_input("Unit cost", min_value=0.0, value=float(proxy_cost), step=1.0)
    cost_label = "your figure"
else:
    unit_cost = float(proxy_cost)
    cost_label = "derived proxy"

markup_pct = st.slider("Markup", min_value=0.0, max_value=2.0, value=0.35, step=0.05)

result = cost_plus(unit_cost=unit_cost, markup_pct=markup_pct)

st.subheader("Cost-plus price")
st.metric("Recommended price", f"{result.recommended_price:.2f}")
st.code(result.formula, language="text")
st.caption(f"Unit cost source: {cost_label}.")

for assumption in result.assumptions:
    st.caption(f"Assumption: {assumption}")

for warning in result.warnings:
    st.warning(warning)
