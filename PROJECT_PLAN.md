# PROJECT_PLAN.md — LLM-Powered Pricing DSS

> **This is the single living document for the project.** Open it at the start of every
> working session and update it at the end of every phase. If something is not written
> here, it did not happen.
>
> **Scope:** this repo is a **software project only**. The thesis document, literature
> review, and all written chapters are the author's own work and live outside this
> repository. Nothing here produces prose deliverables.
>
> **Last updated:** 2026-12-10 · **Current phase:** P6 — Hardening, Postgres, usability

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

Only the objectives this repository can satisfy in software are tracked here.

| ID | Objective | Delivered by |
|---|---|---|
| O1 | Review literature on SME pricing, DSS, and LLMs in business analytics | — *author, outside this repo* |
| O2 | Design a relational schema and populate it from a public dataset | P1 |
| O3 | Implement four pricing methods as deterministic, unit-tested functions | P0, P2 |
| O4 | Use LangChain + Claude for structured, justified recommendations | P3, P4 |
| O5 | Integrate behind a Streamlit interface with supporting charts | P0, P2, P3 |
| O6 | Produce the evaluation evidence: correctness, quality, latency, cost | P5, P6 |

O6 here means **generating the numbers** — test results, metrics CSVs, figures. Interpreting
and writing them up is the author's job.

---

## 2. Status Board

Dates are targets. Fill in **Actual** when a phase's acceptance test passes.

| | Phase | Target | Actual | Acceptance test |
|---|---|---|---|---|
| [x] | **P0** Walking skeleton | Dec 8–10 | 2026-12-08 | `uv run streamlit run app.py` shows a cost-plus price; `uv run pytest` green |
| [x] | **P1** Real data + product picker | Dec 11–16 | 2026-12-08 | Loader runs twice with identical row counts; UI dropdown of real products shows price history + cost-plus on proxy cost with a "proxy" badge |
| [x] | **P2** All four methods + charts | Dec 17–23 | 2026-12-08 | UI shows a 4-row comparison table and a price-vs-competitors chart; ≥20 pricing tests |
| | *Holiday break* | Dec 24–28 | | |
| [x] | **P3** LLM slice | Dec 29–Jan 2 | 2026-12-09 ¹ | Product selection returns a rendered structured recommendation; `test_service.py` passes **offline** |
| [x] | **P4** Groundedness + fail-closed | Jan 5–8 | 2026-12-09 | A tampered response with an invented price is caught, banner shown, retry tested; `llm_runs` populated |
| [x] | **P5** Evaluation harness | Jan 9–14 | 2026-12-10 ² | `run_eval.py` writes a CSV with latency, tokens, USD cost, groundedness per case; saves 3 figures |
| ~ | **P6** Hardening + Postgres + usability | Jan 15–20 | | `DATABASE_URL` is the only change needed for Postgres ✔ (2026-12-10, verified live); README reproduces from clean clone ✔; 5 testers complete a task list — outstanding |

² **P5 is built and proven end to end offline; the live run is unspent.** Every part of
the harness — cases, CSV, cost arithmetic, margin sweep, figures, aggregates — runs today
under `--offline` and is unit-tested. What is missing is not code but measurement: the
numbers in `evaluation/results/` will only mean something once a real model produces them.
Running `uv run python -m evaluation.run_eval` with a key is the whole of the remaining
work, and costs a few cents.

¹ **P3 and P4 are code-complete; only their live halves are unaccepted.** P4's own
acceptance test — a tampered response producing the withheld banner — now runs in the
suite (`test_a_withheld_narrative_renders_the_banner_and_keeps_the_engine_table`), so the
mechanism is demonstrated without a key. What is still unverified is a *real* model
response flowing through it.

**P3 is code-complete but only half-accepted.** Everything offline passes. The live
half of the acceptance test — a real recommendation rendering in the UI — cannot run until
`ANTHROPIC_API_KEY` is set. The code path is built, typed and exercised against `FakeLLM`;
only the network call is unverified. Re-run `uv run python -m pricing_dss.llm` once the key
exists and record the result in §6.

Software work ends at **P6 (Jan 20)**. The remaining time before the deadline is the
author's, for writing — outside this repo.

**Demo-ready checkpoints:** after **P2** (engine + charts, no LLM) and after **P5** (full
system + numbers). Both are good moments to show the supervisor a running system.

### The per-phase ritual — non-negotiable, ~15 minutes

At the end of every phase, before starting the next:

1. Update this file: tick the phase, fill in **Actual**, add a progress report (§6), log any
   decision (§4), record new TODOs (§7).
2. Run the full check — all four, in this order:
   `uv run pytest ; uv run ruff format . ; uv run ruff check . ; uv run mypy`
3. Commit.

Every phase leaves a runnable system and a metric snapshot in §6. Those snapshots are the
raw material the author later writes from — the repo's job is to make sure the evidence
exists and is reproducible, not to write about it.

---

## 3. Current Phase

### P6 — Hardening, Postgres swap, usability (Jan 15 – 20)

**Goal:** make the artefact survive a clean clone, a different database, and someone who
did not build it.

- [x] **Dialect-neutrality proved in code** (2026-12-10) — `tests/test_postgres_ready.py`
      compiles every table definition and every statement the application issues against
      SQLAlchemy's PostgreSQL dialect, and asserts no SQLite-only function appears. An
      audit found no raw SQL anywhere: the loader writes through `to_sql` on the shared
      engine, and every read goes through `queries.py`. The timezone-aware `llm_runs`
      timestamp is asserted specifically, since a naive one would be silently
      reinterpreted by the swap
- [x] **Run against a real PostgreSQL instance** (2026-12-10, PostgreSQL 18.4) — database
      created, loader run twice with identical counts, all 182 tests green, the
      evaluation harness producing figures identical to SQLite, and the app serving with
      a clean log. Four live round-trip tests now run whenever `DATABASE_URL` points at
      PostgreSQL and skip otherwise. **This found a real bug the compile check could not
      — see the decision log and §6**
- [x] **Reproduce from a clean clone** (2026-12-10) — cloned to a fresh directory with no
      `.env` and no database: `uv sync`, loader twice with identical counts, 170 tests
      green, the offline evaluation reproducing identical figures, and Streamlit serving
      HTTP 200 with a clean log. The README needed one addition: a cold first `pytest`
      takes about a minute against ten seconds warm, which otherwise reads as a hang
- [ ] Five testers complete a short task list plus a SUS-lite questionnaire
- [ ] Re-run the end-to-end acceptance (below) after the swap

**Carried into P6 from P5 — the one thing a key unblocks**

```powershell
uv run python -m evaluation.run_eval     # ~46 calls, a few cents, writes the real evidence
```

Then commit `evaluation/results/*.csv` and the three PNGs. Those numbers — groundedness
pass-rate, retries, latency, cost per recommendation, and how far a recommendation moves
with the assumed margin — are O6. Everything that produces them is built and tested; only
the measurement is outstanding.

**Also open before the viva**

- [ ] `CATEGORY_MARGINS` is a flat 0.35 placeholder across all nine categories (§5,
      Assumption 1). Either source real figures or say plainly in the write-up that the
      per-category structure is scaffolding.

**End-to-end acceptance (the thesis demo)**

1. Delete `data/pricing.db`, run the loader, confirm identical row counts on a second run.
2. Launch the UI, pick a product, set a markup, request a recommendation.
3. Confirm four prices, the competitor chart, a narrative citing only engine numbers, the
   proxy-cost badge, and a new `llm_runs` row with latency and token counts.
4. Tamper a recorded response to include an invented price; confirm the red "narrative
   withheld" banner. *(Now also asserted in the suite.)*
5. Point `DATABASE_URL` at PostgreSQL and confirm steps 1–4 pass unchanged.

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
| 2026-12-08 | **This repo is software only.** No thesis chapters, literature review tasks, or prose deliverables are produced here | The author writes the thesis themselves; it is solely their responsibility. The repo's job is to build, test, and make the software work, and to emit reproducible evidence |
| 2026-12-08 | Software work ends at P6 (Jan 20); P7 "write-up buffer" removed as a phase | Writing is out of scope. Remaining calendar time belongs to the author |
| 2026-12-08 | Ignore the earlier `../Thesis Project/` implementation (June 2026, ~700 lines, not in git) | Superseded. Starting clean in `THESIS` avoids inheriting an unreviewed, untested, abandoned structure. Nothing from it is referenced or ported |
| 2026-12-08 | Dataset file is CSV despite a `.xls` extension; stored as `data/raw/retail_price.csv` | Byte inspection shows plain comma-separated text, not an Excel container. Correcting the extension avoids needing an Excel reader and avoids misleading future readers |
| 2026-12-08 | ~~No permanent `AppTest` test for the Streamlit UI~~ — **superseded same day, see below** | Consistent with the testing approach: UI is covered by the README manual checklist. `AppTest` stays a one-off acceptance check run by hand at phase end, not suite weight |
| 2026-12-08 | **Reversed:** one permanent `AppTest` smoke test added (`tests/test_app_smoke.py`) | Evidence beat the prior reasoning. A `DetachedInstanceError` in `app.py` passed all 22 unit tests and was caught only by `AppTest`. Scope stays narrow — does it run, does switching product survive — and costs 1.5s. Layout and chart internals remain manual |
| 2026-12-08 | **Freight removed from the cost proxy** (supersedes the formula in the original plan) | Adding freight made 12 of 52 products (23%) show a cost above their own median selling price. `total_price = qty × unit_price` exactly, so freight is customer-paid, not cost of goods. Kept in `costs.freight_component` for reference. Locked by `test_cost_is_below_median_selling_price` |
| 2026-12-08 | `expire_on_commit=False` on the sessionmaker | The app reads far more than it writes. Committing otherwise expires every loaded attribute, so reading an object after its session closed raises `DetachedInstanceError`. `app.py` additionally converts rows to plain values inside each session block |
| 2026-12-08 | Chart palette: one data hue + a neutral context colour, validated in Python | The dataviz validator is JavaScript and **Node is not installed**, so its checks (lightness band, chroma floor, CVD ΔE, normal-vision floor, contrast) were ported and run against Streamlit's own surfaces. Both modes pass: CVD ΔE 15.9 vs target 8, normal ΔE 17.0+ vs floor 15, contrast ≥3.59. Eyeballing was not an option and guessing was not acceptable |
| 2026-12-08 | `demand_index` excludes the latest period from its own baseline | Including it damps the very spike the index exists to detect. Baseline is the up-to-12 periods *before* the latest, and the window length ships in `PriceResult.inputs` |
| 2026-12-08 | `width="stretch"` replaces `use_container_width=True` | Streamlit flags the latter for removal after 2025-12-31 — already past. Latent breakage on the next upgrade |
| 2026-12-08 | Dropped `get_quantities()` from `queries.py` | `get_sales_history` already returns the rows, so a second query was dead weight once `app.py` extracted parallel typed lists |
| 2026-12-08 | mypy widened from `pricing_dss` only to `pricing_dss` + `app.py` + `tests` | `app.py` was unchecked and had two real type errors. It is also where P1's `DetachedInstanceError` lived — the least-verified file in the project. Narrow type coverage was hiding defects in exactly the place they were occurring |
| 2026-12-09 | **`langchain-anthropic` replaced by the native `anthropic` SDK** (supersedes the original plan's `ChatAnthropic(...).with_structured_output(...)`) | `llm_runs.prompt_tokens` / `completion_tokens` are the source of the O6 cost metrics. The native SDK exposes them as `response.usage.input_tokens` / `.output_tokens`; LangChain's `with_structured_output` discards usage unless called with `include_raw=True` and then requires digging through nested metadata. Also removes a whole dependency layer — `uv sync` uninstalled 17 transitive packages — which suits the beginner-friendliness constraint. `client.messages.parse(output_format=Recommendation)` returns a validated Pydantic object directly, which is all `with_structured_output` was chosen for |
| 2026-12-09 | Default `MODEL_ID` changed from `claude-opus-5` to `claude-haiku-4-5` | Author's choice, on cost. The task is constrained — select one of four precomputed prices, write ≤120 words, restate the figures — and schema enforcement does the structural work, so model capability is not the binding constraint. Haiku is $1/$5 per MTok against Opus's $5/$25. Model choice remains an O6 variable: `MODEL_ID` is logged on every `llm_runs` row, so a final Haiku-vs-Opus comparison is a config change, not a code change |
| 2026-12-09 | **No `temperature` is sent to the API** | The plan specified temperature 0. Sampling parameters are rejected outright (HTTP 400) by the Opus 5 / Sonnet 5 generation, so hardcoding `temperature=0` would break the moment `MODEL_ID` is pointed at a newer model — exactly the swap the design is built to allow. Determinism in this project is the engine's property, not the model's; the LLM only selects and explains |
| 2026-12-09 | No prompt caching in `llm.py` | Considered and rejected rather than overlooked. The system prompt is a few hundred tokens, well below the minimum cacheable prefix, so a `cache_control` block would never fire. Revisit only if the prompt grows past ~2k tokens |
| 2026-12-09 | **Abstraction logged:** a `Recommender` `Protocol` in `service.py` | Required by two rules that would otherwise conflict: CLAUDE.md demands a type annotation on every signature, and the plan demands a *duck-typed* `FakeLLM` with no mocking framework. A `Protocol` is structural typing — it satisfies mypy with zero runtime effect and nothing inherits from it. The alternative, an ABC, would force `FakeLLM` to subclass production code |
| 2026-12-09 | The model call sits behind a button, with its result in `st.session_state` | Streamlit reruns the entire script on every widget interaction. An inline call would bill one API request per slider nudge. The stored report is discarded whenever the product or any parameter changes, so a narrative can never describe inputs other than the ones on screen |
| 2026-12-09 | `llm_runs.created_at` changed to `DateTime(timezone=True)` | The table had never been written to, so there was no data to migrate. Naive timestamps would be silently reinterpreted as local time by the P6 PostgreSQL swap |
| 2026-12-09 | **Both checks run, rather than groundedness replacing `verify_selection`** (the P4 checklist said "swap") | Neither subsumes the other. Groundedness asks whether a number came from the engine; `verify_selection` asks whether the price is the price *of the method the model named*. A response claiming `method=cost_plus, price=39.24` cites a real engine number — the competitor price — so groundedness passes it and only the selection check catches the mismatch. Pinned by `test_a_price_belonging_to_a_different_method_is_rejected` |
| 2026-12-09 | **The engine computes `vs_current_pct`; the model cites it rather than deriving it** | "About 10.6% below your current price" is the most natural sentence a pricing adviser writes, and the comparison table already shows that figure — but it lived only in `app.py`, so groundedness would have flagged the model's most useful phrasing as an invention. The alternative, letting the model work it out, is exactly the arithmetic hard rule 1 forbids. Moving the number into `EngineOutput` keeps the rule intact and lets the narrative speak normally |
| 2026-12-09 | Percentage form (`x × 100`) admitted **only for values of magnitude ≤ 1** | Blanket scaling would admit `2599` for a `25.99` unit cost and `3970` for a `3.97` score. The allow-set has to stay small enough to reject things; `allowed_count` is reported per run so its size travels with the pass-rate |
| 2026-12-09 | The magnitude of a negative engine figure is admitted alongside the signed value | Prose carries the sign in words. Demanding the minus sign would flag "10.6% below the current price" for a `-10.57` delta. The accepted cost is that direction is not verified — recorded as Assumption 8 and asserted by a test so it cannot quietly become an overclaim |
| 2026-12-09 | `Decimal` rather than `float` throughout `groundedness.py` | The allow-set is built by rounding, and binary floats make `35.09` round to something that is not quite `35.09`. A caught consequence: `Decimal("16.0")` and `Decimal("16")` are equal and hash alike, so a set keeps only the first form — string-based assertions on the allow-set test insertion order, not behaviour, and were rewritten to compare numerically |
| 2026-12-09 | P4's acceptance moved from a manual tamper demo into the suite | The checklist called for checking the withheld banner by hand. `AppTest` can inject a report through `session_state`, so the banner, the named bad figure and the surviving engine table are now asserted on every run instead of depending on someone remembering to look |
| 2026-12-09 | `tests/__init__.py` added | `test_service.py` imports `FakeLLM` from `conftest.py`, which CLAUDE.md pins as its location. Without the package marker mypy resolved the same file as both `conftest` and `tests.conftest` and refused to check anything. Making `tests` a package was mypy's own suggested fix and leaves pytest collection unchanged |
| 2026-12-10 | **The loader passes the declared column types to pandas instead of letting it infer them** | A real PostgreSQL run found what the compile check could not. `costs.period` is null for every proxy row, so pandas typed the all-null column as text and emitted `%(period)s::VARCHAR` into a `DATE` column. SQLite accepted it; PostgreSQL rejected it outright. Passing `dtype=` from the model metadata fixes the whole class of inference bug, not just this column. Pinned by a live round-trip test |
| 2026-12-10 | The loader writes all four tables in one transaction | Exposed by the same failure: `costs` broke after three tables had already been written, leaving a half-loaded database that still *looked* loaded. A single `engine.begin()` makes a failed load leave nothing behind |
| 2026-12-10 | Live PostgreSQL tests skip unless `DATABASE_URL` points at PostgreSQL | They are the only tests that need a server, and the suite must stay runnable on a clean clone with nothing installed. On SQLite they skip and say why; on PostgreSQL they run and roll back. Every other test is dialect-agnostic and runs on both |
| 2026-12-10 | `psycopg[binary]` added to the main dependencies, not an optional group | PostgreSQL is the shipping target, so the driver is not optional in the sense that matters. A dependency group would make the documented swap a two-step operation and reintroduce exactly the install friction `DATABASE_URL`-only is meant to avoid. The binary wheel is 2.8 MB and installs without a compiler |
| 2026-12-10 | **Thesis figures are matplotlib, not Plotly** (the plan said "three figures via `charts.py`) | Plotly's static export needs Kaleido, which since v1 drives a headless Chrome. Neither Chrome nor a usable Edge binary is on this machine, and `plotly_get_chrome` would add a ~150 MB download to a clean clone — against the P6 goal. Matplotlib exports PNG with no browser. `charts.py` stays Plotly and stays in the app; `evaluation/figures.py` is static evidence only, and both use the same validated palette |
| 2026-12-10 | The harness is three modules, not one (`harness.py`, `figures.py`, `run_eval.py`) | Logged because the beginner-friendliness constraint says to. `run_eval.py` is the CLI and the only part that touches the database or the network; `harness.py` is the pure half, which is why its arithmetic is unit-testable; `figures.py` is the only file importing matplotlib. One file would have made the testable core inseparable from the API call |
| 2026-12-10 | `run_eval.py` runs as `python -m evaluation.run_eval`, not as a path | Running the file directly puts `evaluation/` on `sys.path` instead of the project root, so `import evaluation.figures` fails. `-m` matches how `pricing_dss.load_data` is already invoked |
| 2026-12-10 | **`--offline` mode with a deterministic stand-in, kept permanently** | Not scaffolding for the missing key. The harness has arithmetic of its own — cost, pass-rate, the sweep — and a dry run is how it stays debuggable without spending money. Its rows carry `mode=offline`, go to a gitignored directory and are rolled back, so they can never be mistaken for a measurement. It lives in `evaluation/`, not `tests/`, because it is a tool, not a test double |
| 2026-12-10 | The margin sweep overrides the unit cost at run time rather than rebuilding the database | The loader derives `unit_cost = median(price) × (1 − margin)`, so the median can be recovered from a stored cost and the formula re-applied. A rebuild per margin would mutate the shared database mid-run. The accepted cost is that swept rows are labelled `user_override` rather than `proxy_v1`; the CSV carries that column so the label travels with the number |
| 2026-12-10 | A case with a hand-entered unit cost is excluded from the sweep | The margin assumption only moves the proxy. Sweeping a pinned cost would buy three identical rows with real tokens, and would read as evidence of insensitivity that is really just arithmetic |
| 2026-12-10 | `PricingParams` gained `extra="forbid"` | The evaluation cases are JSON. A mistyped key silently fell back to the default, so a case would have run at parameters its own `probes` description contradicted — a quietly wrong row in the evidence. Caught by a test that expected the rejection before the model allowed it |
| 2026-12-10 | A case that raises is skipped and reported rather than ending the run | In live mode the calls already made have been paid for. One unusable product should not discard the rest of the set; the run exits non-zero and names what is missing from the CSV |
| 2026-12-10 | Cost rates live in `config.py` as `MODEL_PRICES_PER_MTOK`; an unlisted model yields `None`, not 0 | Cost is a reported result, so a missing rate must be visibly absent rather than silently free. Keeping the table beside `MODEL_ID` means swapping model stays a one-variable change, cost arithmetic included |
| 2026-12-08 | `ruff format` added to the standing commands and the phase ritual | It was absent, so formatting drifted unnoticed until an audit caught it. Four checks now run before every commit |
| 2026-12-08 | `queries.py` ships focused readers, not the planned `get_facts()` bundle | Built `list_products`, `get_product`, `get_sales_history`, `get_cost`, `get_latest_competitor_prices` — the functions P1's UI actually calls. A combined facts bundle has no consumer until the engine and LLM layers exist, so it waits for P2/P3 rather than being guessed at now |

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

### Dataset profile — verified 2026-12-08

`data/raw/retail_price.csv` · 121 KB · committed for reproducibility.

| Property | Value |
|---|---|
| Rows × columns | 676 × 30 |
| Unique products | 52 |
| Categories | 9 (`bed_bath_table`, `computers_accessories`, `consoles_games`, `cool_stuff`, `furniture_decor`, `garden_tools`, `health_beauty`, `perfumery`, `watches_gifts`) |
| Period coverage | 2017-01-01 → 2018-08-01, 20 distinct months |
| Rows per product | min 5 · median 13 · max 20 |
| `unit_price` | min 19.90 · median 89.90 · max 364.00 |
| Nulls | **none, in any column** |
| Duplicate `(product_id, month_year)` | **none** — the unique constraint is safe |

**Date format is `DD-MM-YYYY`** (e.g. `01-05-2017`), always the first of the month. Parse
with `dayfirst=True`; a default parse silently misreads months as days.

**Column mapping confirmed.** Every column the schema below assumed is present:
`product_id`, `product_category_name`, `month_year`, `qty`, `total_price`, `freight_price`,
`unit_price`, `product_photos_qty`, `product_weight_g`, `product_score`, `customers`,
`holiday`, `volume`, `lag_price`, `comp_1/2/3`, `ps1/2/3` (competitor scores), `fp1/2/3`
(competitor freight).

Unused extras, ignored deliberately: `product_name_lenght`, `product_description_lenght`
(the dataset's own misspelling), `weekday`, `weekend`, `month`, `year`, and `s` — `s` is
undocumented upstream, so it is left out rather than guessed at.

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
```

`assumed_margin` is a per-category dict in `config.py`, currently `0.35` for all nine
categories — a placeholder, not a sourced per-category claim.

**Freight was removed from this formula in P1 after testing.** The original version added
`median(freight_price)`, which made 12 of 52 products (23%) show a cost above their own
median selling price. `total_price` equals `qty × unit_price` exactly, so freight is
customer-paid and is not a cost of goods. It is retained in `costs.freight_component` for
reference only. See `data/ASSUMPTIONS.md` #1 and
`test_cost_is_below_median_selling_price`.

**The remaining weakness, stated plainly:** cost is now a fixed fraction of price
(`1 − margin`) for every product, so the proxy carries no independent cost information and
cost-plus on it is partly circular. Any cost derived from this dataset must be a function of
price, so this is unavoidable — which is why the override below is the real mitigation.

Three things make this defensible rather than a hole:

1. Every cost row carries `cost_source='proxy_v1'`, and **any UI or LLM output using cost
   prints a "derived proxy" badge**. No cost-derived number ever appears unlabelled.
2. The UI exposes a numeric **cost override** (`cost_source='user_override'`), demonstrating
   the system is cost-source-agnostic and would accept a real SME's figures.
3. `evaluation/run_eval.py` emits a **margin sensitivity table**: it recomputes every
   recommendation at `assumed_margin ∈ {0.25, 0.35, 0.45}` and writes how far the
   recommended price and the selected method move. The repo produces that table as data;
   what it means is the author's to argue.

### ⚠️ Assumption 6 — "competitors" are category peers, not rival listings *(found in the post-P1 audit)*

`comp_1/2/3` are not competitor prices for the same product. **100% of distinct competitor
values are also some other product's own price within the same category**, drawn from a pool
of only 191 distinct values across 2028 cells. The dataset samples three category peers per
product-month — sometimes including the product itself.

Consequences for `competitor_based`, which P2 implements:

- The median-of-3 anchor **exactly equals our own price in 47.8% of rows**; all three
  competitors equal our price in 16.4%. For those, the method is circular and uninformative
  — the same failure mode as the cost proxy.
- Where the anchor does differ, the gap runs from −83% to +146%. That is category price
  dispersion, not same-product competition.
- 83.6% of rows have at least one differing competitor, so the method is usable; the
  *interpretation* is what must be stated correctly.

P2 contains this by recording `competitors_distinct_from_ours` in `PriceResult.inputs`,
warning when the anchor is within 1% of our current price, and accepting manual competitor
prices in the UI, mirroring the cost override. See `data/ASSUMPTIONS.md` #6.

### Assumption 2 — value-based pricing uses perceived quality, not willingness to pay

`value_based` compares our `product_score` against competitor scores. That is a
**perceived-quality proxy**. True value-based pricing needs willingness-to-pay or elasticity
data, which this dataset does not contain and which is explicitly out of scope. The code
reflects this honestly: the method's `assumptions` field says so in plain words, so the
limitation travels with every result rather than living only in documentation.

### Assumption 3 — dynamic pricing omits inventory pressure

`dynamic` uses a demand index derived from quantity sold. Real dynamic pricing also responds
to stock levels, which are not in the dataset. Omitted and documented rather than faked.

### Assumption 5 — thin price history for some products *(found during the P1 profile)*

The demand index is `qty_last_period / median(qty_trailing_12)`, but **the shortest product
history in this dataset is 5 months**, not 12. Two consequences, both handled explicitly
rather than silently:

- The trailing window uses *whatever periods exist* up to 12, and the actual window length
  is recorded in `PriceResult.inputs` as `trailing_periods` so it is visible and auditable.
- Below a minimum of 3 periods the demand index is not meaningful. `dynamic` then returns a
  warning rather than a confident price, and the UI marks the method as low-confidence.

This matters because a demand index computed from 2 points is noise wearing the costume of a
signal. Reporting the window length turns a hidden weakness into a stated limitation.

### Assumption 8 — groundedness verifies numeric provenance, not meaning *(added in P4)*

The checker answers one question: did this number come from the engine? It does **not**
check direction (a `-10.57` delta is admitted as `10.6` too, because prose carries the
sign in words, so "10.6% above" passes where the engine means below), it does **not**
check that the reasoning is sound, and it has nothing to say about a claim containing no
digits.

Tolerances, documented rather than tuned away: 1% relative with a one-cent floor, explicit
roundings at 0/1/2 dp, the percentage form only for magnitudes ≤ 1, and
`SAFE_LITERALS = {0, 1, 2, 3, 100}` for rhetorical integers. `allowed_count` ships with
every run so the allow-set's size can be read alongside the pass-rate it produced.

The bias is deliberate: a false failure costs a retry and at worst a withheld narrative
with the deterministic table still showing, while a false pass presents an unverified
figure as though the engine produced it. Full detail in `data/ASSUMPTIONS.md` §8.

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

### P1 — Real data + product picker · 2026-12-08

**Shipped:** `config.py`, `models.py` (5 tables, dialect-neutral), `database.py`,
`load_data.py` (CSV → SQLite ETL with competitor unpivot and cost proxy), `queries.py`,
`data/ASSUMPTIONS.md`, and an `app.py` driven by real data — 52-product dropdown, price
history chart, cost-plus on the proxy with a visible badge and a working cost override.

**Row counts, identical across two consecutive runs:** `products` 52, `sales_history` 676,
`competitor_prices` 2028, `costs` 52 — exactly as projected in §5.

**Two real defects found and fixed, both by tests rather than by reading the code:**

1. **The cost proxy was economically broken.** Adding freight put the derived cost *above*
   median selling price for 12 of 52 products. Investigating showed freight is customer-paid
   (`total_price = qty × unit_price` exactly), so it is not cost of goods. Formula corrected;
   regression locked by a test. The residual weakness — cost is now a fixed fraction of
   price, so it carries no independent information — is documented rather than papered over.
2. **`DetachedInstanceError` in the UI.** ORM rows were read after their session closed.
   Fixed with `expire_on_commit=False` plus converting rows to plain values inside each
   session block. **This passed all 22 unit tests** and was caught only by an `AppTest` run,
   which is why a permanent UI smoke test now exists.

**Slipped:** nothing. P1 also finished inside P0's leftover buffer.

**Metrics:** 23 tests, 1.81s total · 1 of 4 pricing methods · 0 LLM calls · $0.00 spent.

### Post-P1 audit · 2026-12-08

A full review before starting P2: clean-state rebuild, whole suite, lint, format, types,
end-to-end arithmetic against real rows, referential integrity, and a dialect-neutrality
check. **Verdict: the project is where the plan says it is.** Every P0 and P1 acceptance
claim was re-verified rather than taken on trust.

**Confirmed working**

- Clean rebuild from a deleted database reproduces exact row counts, twice over.
- Cost proxy arithmetic verified by hand against three products (`bed1`, `garden1`,
  `watches8`) — medians, costs and cost-plus prices all match.
- `cost_plus` is deterministic across 100 calls; every number in its `formula` string is
  reconstructible from `inputs` + output, which is what P4's groundedness check needs.
- Zero orphan rows across `sales_history`, `competitor_prices`, `costs`.
- No SQLite-specific SQL anywhere — the only `sqlite` mentions are the overridable default
  connection string and a docstring, so the P6 Postgres swap holds structurally.

**Three defects found and fixed**

1. **`app.py` was never type-checked.** `[tool.mypy]` covered only `pricing_dss`, and
   `app.py` had two real type errors (a dict of mixed `float`/`str` values collapsing to
   `object`). Fixed by extracting plain scalars, and mypy now covers `pricing_dss`, `app.py`
   **and** `tests` — 12 files instead of 2. Notably, `app.py` is also where P1's
   `DetachedInstanceError` lived: it was the least-verified file in the project, twice over.
2. **Formatting had drifted** — `ruff format` was missing from the standing commands, so it
   was never run. Added to the commands and the phase ritual; one file reformatted.
3. **Assumption 6 discovered** (see §5): `comp_1/2/3` are category peers, not rival
   listings. This materially changes what `competitor_based` can claim and is the second
   circular-input problem after the cost proxy. Documented, with P2 mitigations added to the
   phase checklist.

**Observations carried into P2**

- 19 of 52 products have fewer than 12 periods, so Assumption 5's partial trailing window
  affects 37% of the catalogue — not an edge case.
- No product has fewer than 3 periods, so `MIN_PERIODS_FOR_DYNAMIC` will never trigger on
  this dataset. The guard stays as a correctness invariant for other data, but it buys
  nothing here and should not be cited as a mitigation that is actually doing work.
- Both headline limitations now share one mitigation: **user overrides**. Cost override
  exists; competitor override is a P2 task. That pairing is the honest answer to "your
  inputs are derived from your outputs."

**Metrics after audit:** 23 tests, 1.80s · ruff clean · 16 files formatted · mypy clean over
12 files · 1 of 4 pricing methods · $0.00 spent.

### P2 — All four methods + charts · 2026-12-08

**Shipped:** `competitor_based`, `value_based` and `dynamic` in `pricing.py` plus a pure
`demand_index` helper; `charts.py` with two Plotly figures; a rebuilt `app.py` with a
sidebar of inputs, the four-method comparison chart, the competitor-field chart, a
comparison table with confidence marking, and expanders for warnings, assumptions and raw
engine inputs. Tests grew from 23 to **68**.

**Both Assumption 6 mitigations are live and visibly working.** On `bed1` the competitor
anchor is 39.24 and our price is 39.24, so the method emits *"within 1% of our own price,
so this recommendation is close to circular"* and the table marks it low confidence. The
sidebar accepts manual competitor prices, verified end to end.

**Charts follow a validated palette.** One data hue plus a neutral for context marks (the
emphasis pattern — nominal categories never get a value-ramp). The skill's JS validator
could not run (**no Node on this machine**), so its checks were ported to Python and run:
CVD ΔE 15.9 against a target of 8, normal-vision ΔE 17.8 light / 17.0 dark against a floor
of 15, contrast ≥3.59 in both modes against Streamlit's own surfaces. Dark steps are chosen
for the dark surface, not flipped.

**Three defects found and fixed**

1. **`st.plotly_chart(use_container_width=True)` is past its removal date** — Streamlit
   warns it goes after 2025-12-31, and today is 2026-12-08. Replaced with `width="stretch"`
   in all three call sites. This would have broken on the next Streamlit upgrade.
2. **The same `dict[str, object]` type bug as P1, in a new place.** `history` mixed `date`,
   `float` and `int` in one dict, so `current_price` was `object` and nine mypy errors
   cascaded from it — including two that *looked* like Plotly stub imprecision. Fixed at the
   root with parallel typed lists; all nine went away. Worth remembering: two separate
   defects in `app.py` have now had the same cause.
3. **A PowerShell bulk replace corrupted UTF-8**, turning `·` into `Â·`. Caught by reading
   the file back. Lesson: use the editor, not shell text substitution, on source files.

**One non-finding worth recording.** The competitor override first appeared to do nothing —
changing one of three competitor prices left the recommendation unmoved. That is the median
being robust to a single outlier, which is *why* the method uses a median. Verified properly:
one change holds the anchor, two changes move it, three move it and trip the cost floor. The
test was wrong, not the code.

**Slipped:** nothing. P2 landed inside the P0/P1 buffer, so all of Dec 9–23 is now spare
against a P3 that is blocked on an API key.

**Metrics:** 68 tests, 2.58s · ruff + format + mypy clean over 14 files · 4 of 4 pricing
methods · 0 LLM calls · $0.00 spent.

### P3 — LLM slice · 2026-12-09

**Shipped.** `schemas.py` (`ProductFacts`, `EngineOutput`, `Recommendation`, `LlmCall`),
`llm.py` (prompt constants + the structured-output call + a live `__main__` smoke block),
`service.py` (the orchestrator, the retry, the fail-closed path, the `llm_runs` write),
the `config.py` call cap, and an `app.py` rewritten to collect parameters and render
rather than compute. 25 new tests.

`app.py` no longer computes anything. It reads widget values, hands a `PricingParams` to
`service.build_engine_output`, and renders. The engine table is drawn *before* the model
is consulted and never depends on it, which is what makes a withheld narrative, a missing
key and an unreachable API all degrade to the same harmless state.

**The fail-closed path is real and tested.** Four tests cover it: an invented price triggers
exactly one retry; the retry is told which number failed and what the engine's own figure
was; a second failure withholds the narrative and keeps the engine table; and the call cap
is never exceeded. A fifth covers an API exception failing closed rather than propagating
a stack trace into the UI.

**Three decisions worth re-reading in §4,** because all three deviate from the original
plan: the native `anthropic` SDK replaced `langchain-anthropic` (token counts are an O6
metric and LangChain discards them), no `temperature` is sent (it is a 400 on Opus 5 /
Sonnet 5 and would break the model swap the design exists to allow), and the default model
is now Haiku 4.5.

**Two defects found and fixed**

1. **Tests were writing fabricated rows into `llm_runs`.** The first run of
   `test_log_run_*` committed two rows with invented token counts into the development
   database. `llm_runs` is the source of the thesis's cost and groundedness metrics, so
   test rows would have contaminated a headline result. Fixed with a `rolled_back_session`
   helper that never commits; verified by counting rows before and after a full suite run —
   still 0. The database was rebuilt to discard the two rows already written.
2. **`parsed_output` is not a model field.** Introspection showed `ParsedMessage` exposes
   `id, container, content, diagnostics, model, role, stop_details, stop_reason, type,
   usage` — no `parsed_output`. It is a `property` returning `Optional[T]`, which is why
   `llm.py` checks for `None` before use. Writing this from memory would have produced
   either a wrong attribute or a missing None-guard on the one line that cannot be
   unit-tested.

**Verified, not assumed.** `messages.parse`, its `output_format` parameter, the
`parsed_output` property and the `usage.input_tokens` / `output_tokens` field names were
all confirmed by introspecting the installed SDK rather than recalled. The Streamlit app
was additionally started as a real server (HTTP 200, clean log), not just exercised through
`AppTest`.

**Slipped:** the live half of the acceptance test. Everything offline passes; a real
recommendation has never been rendered because there is no API key. See the footnote on
the status board.

**Metrics:** 93 tests — 90 pure-offline in **0.60s**, plus three `AppTest` cases taking the
full run to 6.3s · ruff + format + mypy clean over 20 files · 25 new tests ·
**0 LLM calls · $0.00 spent** · `llm_runs` rows after a full suite: 0.

### P4 — Groundedness + fail-closed · 2026-12-09

**Shipped.** `groundedness.py` and 28 table-driven tests. The allow-set is built from
every `PriceResult.recommended_price`, every value in `PriceResult.inputs`, the
`ProductFacts`, and the engine's `vs_current_pct` deltas; every number in the model's
prose *and* in its self-declared `cited_numbers` is checked against it. `service.py` now
runs both checks and withholds the narrative if either fails. The UI names the
unverifiable figures and reports the allow-set size.

**The check that P3 could not make.** The distinguishing case is a response carrying the
engine's own price with an invented figure in the prose — `verify_selection` is satisfied
by it, and only groundedness sees the `41.00`.
`test_the_p3_selection_check_alone_would_let_the_tampered_response_through` asserts that
directly, so the new tests cannot pass for the old reason.

**Three deviations from the P4 checklist,** all in §4. Groundedness was meant to *replace*
`verify_selection`; both run instead, because a response naming `cost_plus` while quoting
the competitor price cites a genuine engine number and only the selection check catches
it. The engine now computes `vs_current_pct` so the model can cite a percentage change
instead of deriving one. And the acceptance test moved out of the manual checklist into
`AppTest`, which can inject a report through `session_state`.

**Two findings worth recording**

1. **`Decimal("16.0") == Decimal("16")`, and they hash alike.** A set therefore keeps only
   the form inserted first, so four allow-set tests asserting on `str()` were testing set
   insertion order rather than what the checker accepts. The checker itself was correct —
   it compares numerically throughout — but the tests were rewritten to compare the same
   way. A string assertion about a numeric set is the wrong instrument.
2. **A sound check would have flagged the system's most useful sentence.** The engine
   computed "vs current" percentages only inside `app.py`, so a model writing "10.6% below
   your current price" — the natural phrasing, and one the table already displays — would
   have been treated as hallucinating. Fixing it by loosening the checker would have
   gutted the thesis claim; fixing it by letting the model compute would have broken hard
   rule 1. The number moved into the engine instead.

**One limitation accepted and pinned, not hidden.** Admitting the magnitude of a signed
figure means "10.6% above" passes where the engine means below. Direction is not verified.
That is Assumption 8, and `test_the_checker_verifies_provenance_not_direction` asserts the
limitation so it cannot drift into an overclaim.

**Slipped:** nothing in P4. The live halves of P3 and P4 remain unaccepted for want of a key.

**Metrics:** 129 tests — 125 pure-offline in **1.32s**, four `AppTest` cases taking the
full run to ~20s · ruff + format + mypy clean over 22 files · 36 new tests ·
**0 LLM calls · $0.00 spent** · `llm_runs` rows after a full suite: 0 · groundedness
allow-set on `bed1` at default parameters: **66 figures**, with `vs_current_pct` of
`{cost_plus: -10.58, competitor_based: 0.0, value_based: 0.13, dynamic: -2.37}`.

### P6 (part) — the PostgreSQL swap, run for real · 2026-12-10

**Done:** PostgreSQL 18.4, database `pricing_dss`, loader twice with identical counts
(52 / 676 / 2028 / 52), **182 tests green**, the evaluation harness producing figures
identical to SQLite, the app serving with a clean log. Then switched back to SQLite and
re-ran everything: 178 passed, 4 live tests skipped. The swap works in both directions
and `DATABASE_URL` really is the only thing that changes.

**The bug a compile check could never have caught.** `costs.period` is null for every
proxy row. pandas typed that all-null column as text and emitted
`%(period)s::VARCHAR` into a `DATE` column — which SQLite accepts and PostgreSQL rejects.
Every table definition and every query had already been verified against the PostgreSQL
dialect that morning, and all of it passed, because the defect was not in the schema or
the queries: it was in what pandas inferred at insert time. The fix passes the declared
column types to `to_sql`, which closes the whole class rather than this instance.

**A second defect the same failure exposed.** `costs` broke *after* three tables had
already been written, leaving a database that looked loaded and was not. The four tables
now load inside one transaction, so a failure leaves nothing behind.

**What this means for the write-up.** The static check and the live run are not
redundant, and it is worth saying so: one proves nothing in the code is SQLite-shaped,
the other proves the data actually moves. The second found a defect in the first's blind
spot — the ORM was never the problem, the dataframe was.

**Metrics:** 182 tests — 178 dialect-agnostic, 4 live PostgreSQL (skipped on SQLite) ·
ruff + format + mypy clean over 28 files · green on **both** databases · **0 LLM calls ·
$0.00 spent**.

---

### P6 (part) — Postgres readiness and the clean-clone check · 2026-12-10

**Shipped:** `tests/test_postgres_ready.py`, 8 tests. SQLAlchemy can compile a statement
against a dialect it is not connected to, so the whole read path is rendered as PostgreSQL
and checked without a server: every `CREATE TABLE`, every query in `queries.py`, the
orchestrator's full engine build captured through a `do_orm_execute` listener, and the
`llm_runs` read the harness reports from. A separate audit found no raw SQL in the project
at all.

**What this does and does not settle.** It settles that nothing in the code is
SQLite-shaped — the failure mode where the swap breaks on a column type or a function
name, found on the day with no time left. It does not settle that a real server accepts
the connection or that results match. That half still needs PostgreSQL installed.

**Clean-clone reproduction passed**, with one README gap found: a cold `uv run pytest`
takes about a minute, almost all of it importing Streamlit, where a warm run takes ten
seconds. Someone reproducing the work would reasonably read that as a hang. Noted in the
README with the measured numbers.

**One result worth keeping:** the offline evaluation in the clone produced figures
identical to the ones in the working copy — same method mix, same $0.0358 forecast. The
harness is deterministic across machines, which is what makes a committed CSV evidence
rather than a snapshot.

**Metrics:** 178 tests — 174 offline, four `AppTest` · ruff + format + mypy clean over 28
files · 8 new tests · **0 LLM calls · $0.00 spent**.

---

### P5 — Evaluation harness · 2026-12-10

**Shipped:** `evaluation/` — 16 cases, a 35-column CSV per run, the 25/35/45% margin
sweep, three PNG figures and the printed aggregates. 41 new tests.

**The three deviations from the P5 checklist**, each logged in §4: figures are matplotlib
rather than `charts.py` (no browser on this machine for Plotly's exporter); the harness is
three modules rather than one, so its arithmetic can be unit-tested apart from the API
call; and `run_eval.py` is invoked with `-m`, because running the file by path puts the
wrong directory on `sys.path`.

**Two defects the work surfaced**

1. **A typo in a case file was silently a default.** `PricingParams` accepted unknown
   keys, so `markupp_ct: 0.6` would have run at 0.35 while the case's own description
   claimed otherwise — a wrong row in the evidence that nothing would have flagged.
   `extra="forbid"` now makes it an error. The test was written before the fix and failed,
   which is the only reason it is not still true.
2. **One bad case would have ended a paid run.** `run_case` raising took the whole set
   with it, discarding every call already billed. Failures are now reported and skipped,
   and the exit code says so.

**One thing deliberately not done:** the offline rows were not promoted to results. They
describe a fixed rule, so a 100% pass-rate from them measures the stand-in, not the model.
They live in a gitignored directory and the run prints that they are not evidence.

**Slipped:** the live run. Everything that produces the numbers is built, tested and
proven end to end offline; the numbers themselves wait on `ANTHROPIC_API_KEY`.

**Metrics:** 170 tests — 166 offline in **3.3s**, four `AppTest` cases taking the full run
to **10.4s** · ruff + format + mypy clean over 27 files · 41 new tests · **0 LLM calls ·
$0.00 spent** · `llm_runs` rows after a full suite: 0 · offline dry run: 16 base rows +
30 sweep rows, mean allow-set 64.2 figures, forecast cost at Haiku 4.5 rates
**$0.036 for the full sweep** (estimated tokens, not a measurement).

---

## 7. Open TODOs and Parked Items

### Active

- [ ] **Author decision needed:** the per-category gross-margin values behind the cost proxy
      (§5, Assumption 1) are a placeholder `0.35` across the board. Real per-category
      figures, with a citable source, would materially strengthen the sensitivity analysis.
      Until then the proxy is defensible but generic
- [ ] **Obtain an `ANTHROPIC_API_KEY` and put it in `.env`.** No longer blocking progress —
      P3 shipped offline and P4 is also fully testable offline — but it blocks the live
      acceptance demos and every O6 metric (latency, tokens, USD per recommendation,
      groundedness pass-rate), all of which need real calls. When the key arrives:
      `copy .env.example .env`, fill it in, then `uv run python -m pricing_dss.llm` for a
      one-call smoke test and record the output in §6.
      **`FakeLLM` is not removed at that point** — CLAUDE.md hard rule 2 keeps the suite
      offline permanently. The key adds the live path; it does not replace the fake one
- [x] Dataset downloaded, profiled, and verified against the schema (§5)
- [x] Git identity set **repo-local**: Anar Abdullayev &lt;anarabdullayev222@gmail.com&gt;
- [x] Decided against a permanent `AppTest` UI test (§4)

### Parked — out of scope, deliberately not implemented

These have a visible home here so scope creep has somewhere to go that is not the codebase.
**Zero lines of code for any of them.**

| Parked item | Where it would attach if ever built |
|---|---|
| Natural-language-to-SQL querying agent | A new module beside `queries.py`, same session dependency |
| Retrieval-augmented generation over pricing literature | A retriever feeding extra context into `llm.py`'s prompt |
| What-if / price-elasticity simulation | A new pure function in `pricing.py` returning `PriceResult` |
| Demand forecasting | Replaces the demand index input to `dynamic` |
| Multi-tenant deployment, authentication | Wraps `app.py`; needs a tenant column on every table |
| Real-time competitor scraping | A writer into `competitor_prices`; the schema already supports it |

The architecture is modular enough that each is a drop-in addition rather than a redesign.
That the attachment point is known and named is the useful fact — an unbuilt extension with
a clear seam beats a half-finished one.

---

## 8. Risk Register

| Risk | Mitigation | Status |
|---|---|---|
| Dataset has no cost column | Documented proxy, `cost_source` on every row, UI override, margin sensitivity reported as a *result*, explicit limitations paragraph | Mitigation designed; implement in P1 |
| LLM API spend during development | Tests never hit the network (FakeLLM); temperature 0; `MODEL_ID` allows a cheaper model while iterating; engine JSON kept ~1 KB; call cap in `config.py`; `llm_runs` logging turns actual spend into an O6 result | Open — P3 |
| Beginner gets stuck | **45-minute timebox per blocker**, then ship the boring version: hardcode it, add a TODO to §7, move on. No phase introduces more than one new concept. `CLAUDE.md` records exact commands so the environment is never the blocker | Active, ongoing |
| Evidence not reproducible when the author writes it up | Every metric and figure is produced *by code* (`evaluation/run_eval.py`) into `evaluation/results/`, never hand-copied, so any rerun regenerates it. Per-phase metric snapshots in §6 | Active, ongoing |
| Software overruns into the author's writing time | Software stops at P6 (Jan 20). Phases are vertical slices, so an overrun degrades scope, not the deadline | Active, ongoing |
| Scope creep | Parked list in §7, with each item's attachment point named. Zero code | Active, ongoing |
| Postgres swap breaks late | Keep SQL dialect-neutral from P1 — no SQLite-specific functions. P6 verifies the swap with time to spare | Open — P1 onward |
| 7-week timeline is tight | Phases are **vertical slices**: every one ends in a demonstrable system. If P5 or P6 slips, there is still a working, defensible artefact | Active, ongoing |

---

## 9. Standing Commands

```powershell
uv sync                                        # install / lock dependencies
uv run pytest                                  # full offline suite
uv run ruff format . ; uv run ruff check .     # format, then lint
uv run mypy                                    # types over pricing_dss, app.py and tests
uv run python -m pricing_dss.load_data         # rebuild DB from CSV (P1+, idempotent)
uv run streamlit run app.py                    # the DSS itself
uv run python -m evaluation.run_eval           # metrics CSV + figures (P5+, costs money)
uv run python -m evaluation.run_eval --offline # same, no API calls, no cost
```

### End-to-end acceptance — the demo script (after P5)

1. Delete `data/pricing.db`, run the loader, confirm identical row counts on a second run.
2. Launch the UI, pick a product, set a markup, request a recommendation.
3. Confirm: four prices shown, competitor chart renders, the narrative cites **only** engine
   numbers, the proxy-cost badge appears, and `llm_runs` gained a row with latency and tokens.
4. **Tamper a recorded LLM response to include an invented price; confirm the red
   "narrative withheld" banner appears instead of the narrative.**
5. Point `DATABASE_URL` at Postgres (P6) and confirm steps 1–4 pass unchanged.

**Step 4 is the one that matters most.** It is the empirical demonstration of the project's
central claim — the moment the architecture visibly does its job. It is the thing worth
showing a supervisor or an examiner on a live screen.
