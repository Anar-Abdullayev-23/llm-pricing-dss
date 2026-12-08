"""Streamlit entry point for the pricing DSS.

P0 scope: one product with hardcoded inputs, cost-plus only. Phases P1-P3
replace the hardcoded block with database lookups, the remaining three
pricing methods, and the LLM recommendation.
"""

import streamlit as st

from pricing_dss.pricing import cost_plus

st.set_page_config(page_title="SME Pricing DSS", page_icon="*", layout="centered")

st.title("SME Pricing Decision Support System")
st.caption("Deterministic engine owns the numbers. The LLM layer arrives in phase P3.")

st.subheader("Product")
st.text("Demo product (hardcoded until P1)")

unit_cost = st.number_input("Unit cost", min_value=0.0, value=40.0, step=1.0)
markup_pct = st.slider("Markup", min_value=0.0, max_value=2.0, value=0.35, step=0.05)

result = cost_plus(unit_cost=unit_cost, markup_pct=markup_pct)

st.subheader("Cost-plus price")
st.metric("Recommended price", f"{result.recommended_price:.2f}")
st.code(result.formula, language="text")

for assumption in result.assumptions:
    st.caption(f"Assumption: {assumption}")

for warning in result.warnings:
    st.warning(warning)
