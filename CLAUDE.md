# CLAUDE.md

Conventions for this repository. Read `PROJECT_PLAN.md` first — it holds the current phase,
the decision log, and the assumption register.

## What this project is

A decision support system that recommends pricing strategies for SMEs. A deterministic
Python engine computes candidate prices with four methods; an LLM selects one and explains
it. It is the software artefact behind a Master's thesis (Vistula University). Author is a
beginner coder; software work runs Dec 8 2026 – Jan 20 2027.

## Scope: software only

**This repo is a software project. Do not produce prose deliverables in it.** No thesis
chapters, no literature review, no written report sections, no `thesis/` directory. The
author writes the thesis themselves and it is solely their responsibility.

The repo's job is to build, test, and make the software work — and to emit **reproducible
evidence** (test results, metrics CSVs, figures) that the author can then write from. If a
task would produce prose for a human reader to submit, it belongs outside this repo. Keeping
`PROJECT_PLAN.md`, `CLAUDE.md`, `README.md` and `data/ASSUMPTIONS.md` current is in scope —
those are engineering documents.

## Hard rules

1. **The LLM never computes a number.** Every figure originates in `pricing_dss/pricing.py`
   or the database. The LLM selects, explains, and justifies — nothing else. This is the
   thesis's central claim; code that violates it is wrong even if it works.
2. **Tests never hit the network.** Use the duck-typed `FakeLLM` in `tests/conftest.py`.
   Live API calls belong in an `if __name__ == "__main__"` smoke block or in
   `evaluation/run_eval.py`, never in the suite.
3. **No cost-derived number appears unlabelled.** The dataset has no cost column, so unit
   cost is a documented proxy. Anywhere it surfaces, the "derived proxy" badge surfaces too.
4. **Record assumptions where they are made.** New modelling assumption → `data/ASSUMPTIONS.md`
   *and* a summary line in `PROJECT_PLAN.md` §5.
5. **Keep SQL dialect-neutral.** The project runs on SQLite now and PostgreSQL in P6. No
   SQLite-specific functions.

## Beginner-friendliness is a design constraint

The structure is deliberately flat and plain. Before introducing an abstraction — base
class, registry, decorator, dependency injection, async, a new layer — log it in
`PROJECT_PLAN.md` §4 with a reason. Three similar lines beat a clever abstraction here.
`PROJECT_PLAN.md` §4 also lists what is **deliberately omitted** (Alembic, Docker, `src/`
layout, ABCs, FastAPI); do not add those back without a logged decision.

## Layer map

Reading these six files in order traces a request end to end:

```
app.py            Streamlit widgets in, recommendation and charts out
  service.py      orchestrator: product + params -> report bundle; logs llm_runs
    queries.py    plain read functions over the database
    pricing.py    four pure deterministic functions -> PriceResult
    llm.py        prompt + structured-output call -> Recommendation
    groundedness.py   verifies every cited number against engine output
```

`evaluation/` sits outside that path and is never imported by the app:
`harness.py` (cases, rows, aggregates, the offline stand-in), `figures.py` (static PNGs),
`run_eval.py` (CLI).

Supporting: `config.py` (env vars, category margins), `models.py` (SQLAlchemy tables),
`database.py` (engine, session), `load_data.py` (CSV -> DB ETL), `schemas.py` (Pydantic
models for the LLM boundary), `charts.py` (Plotly figures).

## Commands

```powershell
uv sync                                        # install / lock dependencies
uv run pytest                                  # full offline suite
uv run ruff format . ; uv run ruff check .     # format, then lint
uv run mypy                                    # types over pricing_dss, app.py and tests
uv run python -m pricing_dss.load_data         # rebuild DB from CSV (idempotent)
uv run streamlit run app.py                    # the DSS itself
uv run python -m evaluation.run_eval           # metrics CSV + figures (live, costs money)
uv run python -m evaluation.run_eval --offline # same, no API calls, no cost
```

Run all four checks before committing. `ruff format` is part of the set — skipping it lets
formatting drift until a later run produces a noisy unrelated diff.

Always `uv run ...` — there is no activated virtualenv and no `python` on PATH.

## Conventions

- Python 3.12. Type annotations on every function signature.
- Pydantic v2 for anything crossing a boundary (`PriceResult`, `Recommendation`).
  `PriceResult` is frozen.
- Pricing functions are **pure**: floats in, `PriceResult` out, no DB, no I/O.
- `PriceResult.inputs` must contain **every** number that fed the formula — the groundedness
  checker builds its allow-set from it, so an omission there becomes a false failure.
- Prices round to 2 decimals.
- Default to no comments. Comment only a non-obvious *why*.
- When writing the LLM layer, load the `claude-api` skill first for current model IDs,
  pricing, structured-output and caching syntax. Model comes from `MODEL_ID`
  (default `claude-haiku-4-5`), never hardcoded at a call site.
- The LLM client is the **native `anthropic` SDK**, not LangChain:
  `client.messages.parse(output_format=Recommendation)`. Token counts feed `llm_runs`,
  so never drop `response.usage`. Do not send `temperature` — it is rejected by the
  Opus 5 / Sonnet 5 generation and would break the `MODEL_ID` swap.

## Testing

Test the pricing functions (hand-computed values + edge cases), the groundedness checker
(table-driven), the loader (row counts, idempotency, no null costs), and `service.py`
orchestration including the retry and fail-closed paths.

Do not test the Streamlit UI beyond the narrow `tests/test_app_smoke.py` cases (the rest is
a manual checklist in `README.md`), Plotly internals, or SQLAlchemy itself. The suite is
~170 tests: the 166 non-`AppTest` ones run in about 3 seconds, and the four `AppTest`
cases take the full run to about 10. Keep it roughly there.

The groundedness allow-set is built from `PriceResult.inputs`, `ProductFacts` and
`EngineOutput.vs_current_pct`. Compare numbers in it as `Decimal`, never as strings:
`Decimal("16.0")` and `Decimal("16")` are equal and hash alike, so a set keeps only the
form inserted first and a string assertion tests insertion order instead of behaviour.

`run_eval.py --offline` is a dry run of the harness, not a measurement. Its rows carry
`mode=offline`, go to `evaluation/results/offline/` (gitignored), and are rolled back
rather than committed. Never promote them to evidence, and never let the two directories
mix.

Figures for the thesis are matplotlib PNGs in `evaluation/figures.py`, not Plotly:
Plotly's image export needs a headless Chrome that is not installed here. `charts.py`
stays Plotly and stays in-app. Both use the same palette.

Never let a test commit to `llm_runs`. It is the source of the thesis's cost and
groundedness metrics, so fabricated rows corrupt a result. Use the `rolled_back_session`
helper in `tests/test_service.py`.

## When stuck

45-minute timebox per blocker, then ship the boring version: hardcode it, add a TODO to
`PROJECT_PLAN.md` §7, move on. A working system with a documented shortcut beats an elegant
one that misses the deadline.
