# PROJECT_PLAN.md — LLM-Powered Pricing DSS

> **This is the single living document for the project.** Open it at the start of every
> working session and update it at the end of every phase. If something is not written
> here, it did not happen.
>
> **Last updated:** 2026-12-08 · **Current phase:** P0 — Walking skeleton

---

## 1. The Idea

**Title:** Design, Implementation and Development of an LLM-Powered Decision Support System
for SME Pricing Strategies
**Author:** Anar Abdullayev (68893) · **Supervisor:** Miroslaw Lisiecki · Vistula University

Small and medium enterprises set prices by intuition or simple cost mark-ups. Enterprise
revenue-management software is too expensive, too complex, and assumes a level of data
maturity SMEs do not have. Even an SME that *owns* sales and competitor data lacks the
expertise to turn it into a justified pricing decision.

This project builds a decision support system that closes that gap. Its central claim is a
**separation of duties**:

> ### Deterministic Python owns every number. The LLM owns only the explanation.

Four pricing methods — cost-plus, competitor-based, value-based, dynamic — are implemented
as pure, unit-tested Python functions. Their outputs plus product facts are handed to
Claude, which **selects** one, **justifies** it in business language, and **names the
risks** — but is forbidden from computing, rounding, or inventing any figure. A
**groundedness checker** then verifies *in code* that every number the model cited actually
appears in the engine output. If it does not, the narrative is withheld and the bare
deterministic table is shown instead.

### Why this is a thesis contribution, not just "an app that calls an LLM"

The groundedness check is a concrete, **measurable** anti-hallucination architecture. Its
pass-rate across the evaluation set is a headline result, and the fail-closed behaviour is
demonstrable live at the defence. That is the difference between "we used an LLM" and "we
built a trustworthy LLM system."

### Objectives (from the approved outline)

| ID | Objective | Delivered by |
|---|---|---|
| O1 | Review literature on SME pricing, DSS, and LLMs in business analytics | P7 |
| O2 | Design a relational schema and populate it from a public dataset | P1 |
| O3 | Implement four pricing methods as deterministic, unit-tested functions | P0, P2 |
| O4 | Use LangChain + Claude for structured, justified recommendations | P3, P4 |
| O5 | Integrate behind a Streamlit interface with supporting charts | P0, P2, P3 |
| O6 | Evaluate correctness, quality, usability, latency, cost | P5, P6 |

---

## 2. Status Board

Dates are targets. Fill in **Actual** when a phase's acceptance test passes.

| | Phase | Target | Actual | Acceptance test |
|---|---|---|---|---|
| [x] | **P0** Walking skeleton | Dec 8–10 | 2026-12-08 | `uv run streamlit run app.py` shows a cost-plus price; `uv run pytest` green |
| [ ] | **P1** Real data + product picker | Dec 11–16 | | Loader runs twice with identical row counts; UI dropdown of real products shows price history + cost-plus on proxy cost with a "proxy" badge |
| [ ] | **P2** All four methods + charts | Dec 17–23 | | UI shows a 4-row comparison table and a price-vs-competitors chart; ≥20 pricing tests |
| | *Holiday break* | Dec 24–28 | | |
| [ ] | **P3** LLM slice | Dec 29–Jan 2 | | Product selection returns a rendered structured recommendation; `test_service.py` passes **offline** |
| [ ] | **P4** Groundedness + fail-closed | Jan 5–8 | | A tampered response with an invented price is caught, banner shown, retry tested; `llm_runs` populated |
| [ ] | **P5** Evaluation harness | Jan 9–14 | | `run_eval.py` writes a CSV with latency, tokens, USD cost, groundedness per case; saves 3 figures |
| [ ] | **P6** Hardening + Postgres + usability | Jan 15–20 | | `DATABASE_URL` is the only change needed for Postgres; README reproduces from clean clone; 5 testers complete a task list |
| [ ] | **P7** Write-up buffer | Jan 21–30 | | All chapters drafted; figures regenerated from code |

**Supervisor demos:** after **P2** (engine + charts, no LLM) and after **P5** (full system + numbers).

### The per-phase ritual — non-negotiable, 30–60 minutes

At the end of every phase, before starting the next:

1. Write the matching chapter stub in `thesis/chapters/`.
2. Update this file: tick the phase, fill in **Actual**, add a progress report (§6), log any
   decision (§4), record new TODOs (§7).
3. Commit.

The write-up is the thing most likely to sink this project. The ritual is what prevents it.

---

## 3. Current Phase

### P0 — Walking skeleton (Dec 8–10)

**Goal:** prove the toolchain works end to end before any complexity exists.

- [x] `pyproject.toml` with all runtime and dev dependencies
- [x] `pricing_dss/pricing.py` — `PriceResult`, `floor_guard`, `cost_plus`
- [x] `tests/test_pricing.py` — 9 tests
- [x] `app.py` — Streamlit UI, hardcoded product, cost-plus only
- [x] `PROJECT_PLAN.md`, `CLAUDE.md`, `README.md`, `.gitignore`
- [x] `git init` + first commit (`8b6793e`)
- [x] `uv sync` — Python 3.12.13, 77 packages locked in `uv.lock`
- [x] Both acceptance commands pass

**Acceptance test — PASSED 2026-12-08**

```powershell
uv run pytest                  # 9 passed in 0.02s
uv run ruff check .            # All checks passed
uv run mypy pricing_dss        # no issues in 2 source files
uv run streamlit run app.py    # renders; price tracks the slider
```

UI verified via `streamlit.testing.v1.AppTest`: no exception on load,
40.00 x 1.35 = 54.00, markup 0 gives price equal to cost, cost 0 gives 0.00.
That covers the first three items of the README manual checklist.

**Blockers:** none.

**Next up (P1):** download the Kaggle *Retail Price Optimization* dataset to
`data/raw/retail_price.csv`, then write `models.py`, `database.py`, `load_data.py`,
`queries.py`. **First task of P1 is to verify the actual column names** against §5 — the
schema below is written from the dataset's documented shape and must be confirmed, not
assumed.

---

## 4. Decision Log

One line per decision, dated. Never delete an entry — supersede it.

| Date | Decision | Why |
|---|---|---|
| 2026-12-08 | Timeline compressed to 7 weeks (Dec 8 → Jan 30) | Outline dated 2 June 2026; implementation starting Dec 8 |
| 2026-12-08 | **SQLite first**, PostgreSQL swap in P6 | Neither Docker nor Postgres installed. SQLAlchemy keeps code DB-agnostic, so the swap is one connection string. Thesis still ships on Postgres |
| 2026-12-08 | Dataset: Kaggle **Retail Price Optimization** | Only candidate with explicit competitor price columns (`comp_1/2/3`), which the competitor-based and dynamic methods need directly |
| 2026-12-08 | Python 3.12 managed by `uv` | Already on disk; satisfies the outline's 3.11+ |
| 2026-12-08 | Docker deferred to an optional appendix | `uv.lock` + pinned Python already delivers reproducibility |
| 2026-12-08 | LLM model via `MODEL_ID` env var, default `claude-opus-5` | Makes model choice a measurable O6 variable rather than a code change; the outline's own risk section permits a cheaper model during development |
| 2026-12-08 | All dependencies installed up front rather than per phase | One `uv sync`; avoids repeated environment friction for a beginner |

### Deliberately omitted — and why

These are **choices**, not oversights. Be ready to defend each at the viva.

| Omitted | Reason |
|---|---|
| **Alembic migrations** | Schema rebuilds from CSV in seconds. `create_all` + drop-and-reload is strictly simpler and migrations add zero thesis value |
| **Docker (initially)** | Not installed; `uv.lock` covers reproducibility |
| **`src/` layout** | Nothing is published to PyPI; a flat package avoids import-path confusion |
| **Abstract base class / strategy registry for the four methods** | Four plain functions returning the same model, selected by a 4-entry dict in `service.py`. An ABC would hide the maths behind indirection — and the maths *is* the thesis |
| **FastAPI** | Streamlit imports `service.py` in-process. An HTTP hop doubles the moving parts for zero gain |
| **Repository pattern, DI container, async, logging framework** | Premature at this scale |
| **A shared decorator for the cost floor check** | Four repeated calls to `floor_guard` are easier to read than a decorator |

---

## 5. Data Model and Assumption Register

> **Full assumption detail lives in `data/ASSUMPTIONS.md` (created in P1).** This section is
> the summary.

Five tables. Competitor data is **unpivoted** from wide (`comp_1..3`) to tidy rows, which
makes "median competitor price" a one-line aggregate and makes a fourth competitor a data
change rather than a schema change.

| Table | Columns |
|---|---|
| `products` | `product_id` PK, `category`, `weight_g`, `volume_cm3`, `photos_qty`, `latest_score` |
| `sales_history` | `id` PK, `product_id` FK, `period`, `unit_price`, `qty`, `total_price`, `freight_price`, `customers`, `lag_price`, `holiday` — unique(`product_id`, `period`) |
| `competitor_prices` | `id` PK, `product_id` FK, `period`, `competitor`, `price`, `score`, `freight` — 3 rows per product-month |
| `costs` | `id` PK, `product_id` FK, `period`, `unit_cost`, `cost_source`, `assumed_margin`, `freight_component`, `notes` |
| `llm_runs` | `id` PK, `product_id`, `created_at`, `model_id`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `groundedness_passed`, `retry_count`, `raw_json` — append-only |

`llm_runs` is quietly important: it makes the O6 numbers (latency, token cost, groundedness
pass-rate) a **by-product of normal operation** rather than a separate measurement exercise.

### ⚠️ Assumption 1 — the cost proxy (the one honest-risk item)

**The dataset has no cost column, and cost-plus pricing needs one.** Rather than hide this,
it becomes a reported result. Implemented once in `load_data.py`:

```
unit_cost_proxy = median(unit_price per product) × (1 − assumed_margin[category])
                  + median(freight_price per product)
```

`assumed_margin` is a per-category dict in `config.py`, default `0.35`, sourced from
published retail gross-margin benchmarks and cited in `data/ASSUMPTIONS.md`.

Three things make this defensible rather than a hole:

1. Every cost row carries `cost_source='proxy_v1'`, and **any UI or LLM output using cost
   prints a "derived proxy" badge**. No cost-derived number ever appears unlabelled.
2. The UI exposes a numeric **cost override** (`cost_source='user_override'`), demonstrating
   the system is cost-source-agnostic and would accept a real SME's figures.
3. The evaluation chapter includes a **margin sensitivity table**: recompute every
   recommendation at `assumed_margin ∈ {0.25, 0.35, 0.45}` and report how far the
   recommended price and the selected method move.

### Assumption 2 — value-based pricing uses perceived quality, not willingness to pay

`value_based` compares our `product_score` against competitor scores. That is a
**perceived-quality proxy**. True value-based pricing needs willingness-to-pay or elasticity
data, which this dataset does not contain and which is explicitly out of scope. State this
plainly in the thesis; do not overclaim.

### Assumption 3 — dynamic pricing omits inventory pressure

`dynamic` uses a demand index derived from quantity sold. Real dynamic pricing also responds
to stock levels, which are not in the dataset. Omitted and documented rather than faked.

### Assumption 4 — the dataset is Brazilian e-commerce, not a European SME

Declare the currency and market mismatch openly. The **methods are market-agnostic**, and
the UI accepts cost and competitor overrides, so the artefact would work on an SME's own
data. The dataset demonstrates the system; it does not constitute the market claim.

---

## 6. Progress Reports

One short entry per phase. What shipped, what slipped, metric snapshot.

### P0 — Walking skeleton · 2026-12-08

**Shipped:** repo scaffold with `uv` (Python 3.12), `PriceResult` + `floor_guard` +
`cost_plus` in `pricing_dss/pricing.py`, 9 passing tests, a Streamlit UI with live cost-plus
calculation, and the two living documents.

**Slipped:** nothing.

**Metrics:** 9 tests · 1 of 4 pricing methods · 0 LLM calls · $0.00 spent.

**Note:** completed on day 1 of a 3-day window, so P1 can start early. The buffer is worth
keeping rather than spending — P3 (LLM) and P5 (evaluation) are the phases most likely to
overrun.

---

## 7. Open TODOs and Parked Items

### Active

- [ ] **P1 first task:** download the dataset and **verify actual column names** against §5
- [ ] Find and cite real sources for the per-category gross-margin benchmarks (§5,
      Assumption 1) — currently a placeholder 0.35
- [ ] Obtain an `ANTHROPIC_API_KEY` and put it in `.env` — needed before P3 starts Dec 29
- [ ] Decide whether to commit a one-line `AppTest` smoke test for `app.py`. It caught
      nothing today but would catch "the app crashes on load", runs offline in
      milliseconds, and does not touch Plotly internals or widget layout. Currently the UI
      is manual-checklist only (see §4 decision on not testing the UI)
- [ ] Git identity is set **repo-local** to Anar Abdullayev
      &lt;abdullayevanar2311@gmail.com&gt;. Change it with `git config user.name` / `user.email`
      if the thesis should be committed under a university address

### Parked — out of scope, deliberately not implemented

These have a visible home here so scope creep has somewhere to go that is not the codebase.
Each gets a paragraph in the thesis's Future Work chapter and **zero lines of code**.

- Natural-language-to-SQL querying agent over the database
- Retrieval-augmented generation over pricing literature
- What-if / price-elasticity simulation and demand forecasting
- Multi-tenant deployment, authentication, production hardening
- Real-time competitor scraping or live market feeds

The architecture is modular enough that each could be added as a drop-in module without
redesign. Saying so, and showing where each would attach, is worth more marks than a
half-finished implementation of any of them.

---

## 8. Risk Register

| Risk | Mitigation | Status |
|---|---|---|
| Dataset has no cost column | Documented proxy, `cost_source` on every row, UI override, margin sensitivity reported as a *result*, explicit limitations paragraph | Mitigation designed; implement in P1 |
| LLM API spend during development | Tests never hit the network (FakeLLM); temperature 0; `MODEL_ID` allows a cheaper model while iterating; engine JSON kept ~1 KB; call cap in `config.py`; `llm_runs` logging turns actual spend into an O6 result | Open — P3 |
| Beginner gets stuck | **45-minute timebox per blocker**, then ship the boring version: hardcode it, add a TODO to §7, move on. No phase introduces more than one new concept. `CLAUDE.md` records exact commands so the environment is never the blocker | Active, ongoing |
| Write-up left too late | Chapter stub per phase (the §2 ritual); all figures produced *by code* into `thesis/figures/` so they regenerate after any change; two supervisor demos | Active, ongoing |
| Scope creep | Parked list in §7 + Future Work chapter. Zero code | Active, ongoing |
| Postgres swap breaks late | Keep SQL dialect-neutral from P1 — no SQLite-specific functions. P6 verifies the swap with time to spare | Open — P1 onward |
| 7-week timeline is tight | Phases are **vertical slices**: every one ends in a demonstrable system. If P5 or P6 slips, there is still a working, defensible artefact | Active, ongoing |

---

## 9. Standing Commands

```powershell
uv sync                                        # install / lock dependencies
uv run pytest                                  # full offline suite
uv run ruff check . ; uv run mypy pricing_dss  # lint + types
uv run python -m pricing_dss.load_data         # rebuild DB from CSV (P1+, idempotent)
uv run streamlit run app.py                    # the DSS itself
uv run python evaluation/run_eval.py           # metrics CSV + figures (P5+)
```

### End-to-end acceptance — the thesis demo (after P5)

1. Delete `data/pricing.db`, run the loader, confirm identical row counts on a second run.
2. Launch the UI, pick a product, set a markup, request a recommendation.
3. Confirm: four prices shown, competitor chart renders, the narrative cites **only** engine
   numbers, the proxy-cost badge appears, and `llm_runs` gained a row with latency and tokens.
4. **Tamper a recorded LLM response to include an invented price; confirm the red
   "narrative withheld" banner appears instead of the narrative.**
5. Point `DATABASE_URL` at Postgres (P6) and confirm steps 1–4 pass unchanged.

**Step 4 is the one that matters most.** It is the empirical demonstration of the thesis's
central claim, and it is what to show the supervisor and the examiners.
