"""Streamlit entry point for the pricing DSS.

Widgets in, recommendation and charts out. The engine and the model call both live in
service.py; this file only collects parameters and renders what comes back.

Two things here are deliberate rather than incidental:

Streamlit reruns this whole script on every widget change, so the model call sits behind
a button and its result is kept in session_state. Calling it inline would bill one API
request per slider nudge.

The deterministic table is rendered before and independently of the model, so a withheld
narrative, a missing API key or an unreachable API all still leave a working DSS.
"""

from statistics import median
from typing import cast

import pandas as pd
import streamlit as st

from pricing_dss.charts import METHOD_LABELS, competitor_comparison, method_comparison
from pricing_dss.config import ANTHROPIC_API_KEY, MODEL_ID
from pricing_dss.database import get_session
from pricing_dss.llm import AnthropicRecommender
from pricing_dss.pricing import Position
from pricing_dss.queries import (
    get_cost,
    get_latest_competitor_prices,
    get_sales_history,
    list_products,
)
from pricing_dss.service import PricingParams, Report, build_engine_output, build_report

st.set_page_config(page_title="SME Pricing DSS", layout="wide")


def is_dark() -> bool:
    try:
        return bool(st.context.theme.type == "dark")
    except Exception:
        return False


st.title("SME Pricing Decision Support System")
st.caption("The deterministic engine owns every number. The model selects and explains one.")

with get_session() as session:
    catalogue = [(p.product_id, p.category) for p in list_products(session)]

if not catalogue:
    st.error("No products found. Run: uv run python -m pricing_dss.load_data")
    st.stop()

labels = {f"{pid} - {category.replace('_', ' ')}": pid for pid, category in catalogue}
product_id = labels[st.selectbox("Product", labels.keys())]

# Display-only reads. The engine's own inputs come from service.build_engine_output;
# these feed widget defaults and the history chart, which service has no business knowing
# about.
with get_session() as session:
    history = get_sales_history(session, product_id)
    periods = [h.period for h in history]
    prices = [h.unit_price for h in history]

    dataset_competitor_prices = [c.price for c in get_latest_competitor_prices(session, product_id)]

    cost_row = get_cost(session, product_id)
    proxy_cost = cost_row.unit_cost if cost_row else 0.0
    cost_source = cost_row.cost_source if cost_row else "none"
    assumed_margin = cost_row.assumed_margin if cost_row else 0.0
    freight_component = cost_row.freight_component if cost_row else 0.0

# ---------------------------------------------------------------- inputs (sidebar)

st.sidebar.header("Inputs")

st.sidebar.subheader("Unit cost")
if cost_source == "proxy_v1":
    st.sidebar.caption(
        f"Proxy {proxy_cost:.2f} = median(price) x (1 - {assumed_margin:.2f}). "
        f"Freight {freight_component:.2f} is customer-paid and excluded."
    )
if st.sidebar.checkbox("Override unit cost"):
    unit_cost_override: float | None = st.sidebar.number_input(
        "Unit cost", min_value=0.0, value=proxy_cost, step=1.0
    )
else:
    unit_cost_override = None

st.sidebar.subheader("Competitor prices")
if st.sidebar.checkbox("Override competitor prices"):
    competitor_override: list[float] | None = [
        st.sidebar.number_input(
            f"Competitor {i}", min_value=0.01, value=float(price), step=1.0, key=f"comp_{i}"
        )
        for i, price in enumerate(dataset_competitor_prices, start=1)
    ]
else:
    competitor_override = None

st.sidebar.subheader("Method parameters")
params = PricingParams(
    position=cast(
        Position,
        st.sidebar.radio("Competitor position", ["undercut", "match", "premium"], index=1),
    ),
    delta_pct=st.sidebar.slider("Undercut / premium delta", 0.0, 0.5, 0.05, 0.01),
    markup_pct=st.sidebar.slider("Cost-plus markup", 0.0, 2.0, 0.35, 0.05),
    max_premium_pct=st.sidebar.slider("Value-based max premium", 0.0, 1.0, 0.20, 0.05),
    sensitivity=st.sidebar.slider("Dynamic sensitivity", 0.0, 1.0, 0.15, 0.05),
    unit_cost_override=unit_cost_override,
    competitor_prices_override=competitor_override,
)

# ---------------------------------------------------------------- engine

with get_session() as session:
    engine = build_engine_output(session, product_id, params)

facts = engine.facts
results = engine.results
current_price = facts.current_price
competitor_prices = competitor_override or dataset_competitor_prices
cost_label = "your figure" if facts.cost_source == "user_override" else "derived proxy"

# A stored recommendation describes one exact set of inputs. Changing any of them makes it
# stale, so drop it rather than show a narrative that no longer matches the table.
fingerprint = (product_id, params.model_dump_json())
if st.session_state.get("fingerprint") != fingerprint:
    st.session_state.report = None
st.session_state.fingerprint = fingerprint

# ---------------------------------------------------------------- output

left, right = st.columns([3, 2])

with left:
    st.subheader("Candidate prices")
    st.caption(
        f"{facts.category.replace('_', ' ')} / current price {current_price:.2f} / "
        f"unit cost {facts.unit_cost:.2f} ({cost_label}) / "
        f"{'your figures' if competitor_override else 'dataset category peers'} as competitors"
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

# ---------------------------------------------------------------- recommendation


def render_recommendation(report: Report) -> None:
    st.subheader("Model recommendation")

    if report.recommendation is None:
        st.error(f"**Narrative withheld.** {report.withheld_reason}")
        st.caption(
            "The model could not justify a price using only engine numbers, so its "
            "explanation is not shown. The deterministic table above is unaffected."
        )
        if report.groundedness is not None and report.groundedness.unsupported:
            st.caption(
                "Unverifiable figures: "
                + ", ".join(f"{v:g}" for v in report.groundedness.unsupported)
            )
        return

    rec = report.recommendation
    chosen = METHOD_LABELS.get(rec.recommended_method, rec.recommended_method)

    one, two, three = st.columns(3)
    one.metric("Method", chosen)
    two.metric("Price", f"{rec.recommended_price:.2f}")
    three.metric("Model confidence", rec.confidence)

    st.markdown(rec.justification)

    st.markdown("**Risks**")
    for risk in rec.risks:
        st.markdown(f"- {risk}")

    if report.engine.facts.cost_source == "proxy_v1":
        st.caption(
            "Any cost-based claim above rests on a derived proxy, not a measured cost "
            "(data/ASSUMPTIONS.md #1)."
        )

    verified = (
        f"every number verified against {report.groundedness.allowed_count} engine figures"
        if report.groundedness is not None
        else "unverified"
    )
    st.caption(
        f"{report.model_id} / {report.attempts} attempt(s) / "
        f"{report.prompt_tokens} in + {report.completion_tokens} out tokens / "
        f"{report.latency_ms} ms / {verified}"
    )


if st.button("Ask the model to recommend one", type="primary"):
    if not ANTHROPIC_API_KEY:
        st.warning(
            f"**No API key, so no model call was made.** Set `ANTHROPIC_API_KEY` in `.env` "
            f"to enable this (the model would be `{MODEL_ID}`). Everything above is "
            f"computed offline by the deterministic engine and is unaffected."
        )
    else:
        with st.spinner("Asking the model to select one of the four prices..."):
            with get_session() as session:
                st.session_state.report = build_report(
                    session, product_id, params, AnthropicRecommender()
                )

if st.session_state.get("report") is not None:
    render_recommendation(st.session_state.report)

# ---------------------------------------------------------------- detail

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

with st.expander("Engine inputs (the only numbers the model is allowed to cite)"):
    for r in results:
        st.markdown(f"**{METHOD_LABELS.get(r.method, r.method)}**")
        st.json(r.inputs, expanded=False)

with st.expander("Price and demand history"):
    st.line_chart(pd.Series(prices, index=periods, name="unit_price"))
    dynamic_inputs = results[3].inputs
    st.caption(
        f"{len(periods)} monthly periods, {periods[0]} to {periods[-1]}. "
        f"Demand index {dynamic_inputs['demand_index']:.3f} from a "
        f"{int(dynamic_inputs['trailing_periods'])}-period baseline."
    )
