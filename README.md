# LLM-Powered Decision Support System for SME Pricing Strategies

Master's thesis artefact — Anar Abdullayev, Vistula University.
Supervisor: Miroslaw Lisiecki.

A deterministic Python engine computes candidate prices using four pricing methods
(cost-plus, competitor-based, value-based, dynamic). An LLM then selects one, justifies it in
business language, and names the risks — without being allowed to compute any number itself.
A groundedness checker verifies in code that every figure the model cites actually came from
the engine; if it did not, the narrative is withheld.

See [PROJECT_PLAN.md](PROJECT_PLAN.md) for the idea, phase plan, decisions and assumptions.

## Reproduce

```powershell
git clone <repo> ; cd THESIS
uv sync                                  # 1. install Python 3.12 + dependencies
copy .env.example .env                   # 2. add your ANTHROPIC_API_KEY  (needed from P3)
uv run python -m pricing_dss.load_data   # 3. build the database from the CSV  (P1+)
uv run pytest                            # 4. run the offline test suite
uv run streamlit run app.py              # 5. open the DSS
```

`uv` manages the Python version and the virtualenv; there is nothing to activate. Install it
from <https://docs.astral.sh/uv/> if it is missing.

## Manual UI checklist

The test suite deliberately does not cover the Streamlit layer. Walk this instead:

- [ ] The app loads without an error banner
- [ ] The product dropdown lists 52 real products from the database
- [ ] Changing a sidebar parameter updates the affected prices immediately
- [ ] Setting a cost-plus markup of 0 makes that price equal the unit cost
- [ ] The sidebar shows the cost proxy's derivation, and overriding it moves only cost-plus
- [ ] All four methods appear in the comparison table with a `vs current` column
- [ ] Both charts render: four-method comparison and the competitor field
- [ ] On `bed1`, the competitor method is marked low confidence with a circularity warning
- [ ] Overriding two or more competitor prices moves the competitor recommendation
- [ ] The charts stay legible in both light and dark theme
- [ ] The recommendation names one of the four methods and cites only engine numbers *(P3+)*
- [ ] A response containing an invented number shows the "narrative withheld" banner *(P4+)*

## Data

Kaggle *Retail Price Optimization* (Brazilian e-commerce), committed at
`data/raw/retail_price.csv` (121 KB) for reproducibility.

676 rows · 52 products · 9 categories · 20 monthly periods (Jan 2017 – Aug 2018) · no nulls.
Dates are `DD-MM-YYYY`, so parse with `dayfirst=True`. The file arrived with a `.xls`
extension but is plain CSV; it is stored with the correct extension.

The dataset has **no cost column**, so unit cost is a documented proxy — see
[data/ASSUMPTIONS.md](data/ASSUMPTIONS.md) and `PROJECT_PLAN.md` §5. Every cost-derived
figure is labelled as such in the UI, and the UI accepts a manual cost override.

## Future work — deliberately not implemented

Each of the following is architecturally reachable as a drop-in module. None is implemented,
by design, to protect the scope of a 7-week build. `PROJECT_PLAN.md` §7 names the exact
attachment point for each:

- Natural-language-to-SQL querying agent over the database
- Retrieval-augmented generation over pricing literature
- What-if / price-elasticity simulation and demand forecasting
- Multi-tenant deployment, authentication, production hardening
- Real-time competitor scraping or live market feeds
