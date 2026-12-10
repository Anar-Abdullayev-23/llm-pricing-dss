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
copy .env.example .env                   # 2. add your ANTHROPIC_API_KEY  (optional, see below)
uv run python -m pricing_dss.load_data   # 3. build the database from the CSV  (P1+)
uv run pytest                            # 4. run the offline test suite
uv run streamlit run app.py              # 5. open the DSS
```

`uv` manages the Python version and the virtualenv; there is nothing to activate. Install it
from <https://docs.astral.sh/uv/> if it is missing.

**Verified from a clean clone on 2026-12-10**: all five steps above, plus
`uv run python -m evaluation.run_eval --offline`, run without edits on a machine with no
`.env` and no database. The first `uv run pytest` on a cold cache takes about a minute —
mostly importing Streamlit for the four UI tests. Subsequent runs take about ten seconds.
Running the loader twice gives identical row counts (52 / 676 / 2028 / 52), which is the
idempotency check.

**The API key is optional.** Without it the deterministic engine, all four methods, both
charts and the full test suite work unchanged; only the "Ask the model" button is inert,
and it says so. The test suite never calls the network under any configuration — it uses
the `FakeLLM` in `tests/conftest.py`, permanently, so results stay reproducible and free.
With a key set, `uv run python -m pricing_dss.llm` makes one real call and prints the
recommendation, tokens and latency.

## Evaluation evidence

```powershell
uv run python -m evaluation.run_eval --offline   # dry run: no API calls, no cost
uv run python -m evaluation.run_eval             # the real run; needs ANTHROPIC_API_KEY
```

Sixteen scenarios in `evaluation/eval_cases.json` span the categories, thin and thick
history, the circularity and below-cost warnings, a hand-entered unit cost and
hand-entered competitor prices. Each runs once at the stored 35% margin and again at 25%
and 45%, so the cost proxy's influence is reported rather than assumed.

The run writes `eval_runs.csv`, `margin_sensitivity.csv` and three PNGs to
`evaluation/results/`, and prints the aggregates: groundedness pass-rate, retries,
latency, tokens and USD cost per recommendation. A live run is roughly 46 calls — a few
cents at Haiku rates.

`--offline` swaps the model for a fixed rule so the whole harness can be exercised for
free. Those rows are labelled `mode=offline`, written to `evaluation/results/offline/`,
and rolled back rather than committed: they prove the pipeline works, and they are not
evidence about a model.

## Running on PostgreSQL

The database is a connection string, not a code path: `DATABASE_URL` is the only thing
that changes. `tests/test_postgres_ready.py` proves this statically — it compiles every
table definition and every statement the application issues against SQLAlchemy's
PostgreSQL dialect — and the steps below prove it against a real server.

```powershell
# The Windows installer does not put its tools on PATH; use the full path, or your own
# version number in place of 18.
& "C:\Program Files\PostgreSQL\18\bin\createdb.exe" -U postgres pricing_dss   # asks for the password
# in .env, comment out the SQLite line and uncomment the postgresql+psycopg one
uv run python -m pricing_dss.load_data           # build the schema and load the CSV
uv run python -m pricing_dss.load_data           # again: row counts must be identical
uv run pytest                                    # the whole suite, now against Postgres
uv run streamlit run app.py
```

**Verified on PostgreSQL 18.4, 2026-12-10**: loader twice with identical counts, 182
tests green, the evaluation harness producing figures identical to SQLite, and the app
serving cleanly — then switched back to SQLite and re-verified. The four tests in
`tests/test_postgres_ready.py` marked `live` run only when `DATABASE_URL` points at
PostgreSQL and skip otherwise, so a clean clone with nothing installed still runs the
whole suite.

Nothing else changes — not the models, not the queries, not the loader. Switching back is
the same edit in reverse. The driver (`psycopg`) is already a dependency, so no install
step is needed either way.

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
- [ ] With no `ANTHROPIC_API_KEY` set, "Ask the model to recommend one" shows a warning and
      leaves every chart and the comparison table intact
- [ ] With a key set, the recommendation names one of the four methods, and its price is
      one of the four prices in the table *(P3+)*
- [ ] Changing any slider after a recommendation clears it, rather than leaving a narrative
      that describes the old numbers *(P3+)*
- [ ] On a proxy-cost product the recommendation carries the "derived proxy" caption *(P3+)*
- [ ] A response containing an invented number shows the "narrative withheld" banner, the
      unverifiable figures are named, and the comparison table is still shown *(P4+)*
      — now covered by `tests/test_app_smoke.py`, so this is a spot-check rather than
      the only guard
- [ ] The recommendation's percentage comparisons match the `vs current` column exactly,
      rather than being the model's own arithmetic *(P4+)*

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
