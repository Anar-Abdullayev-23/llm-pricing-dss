"""Run the evaluation set and write the thesis evidence.

    uv run python evaluation/run_eval.py              # live, needs ANTHROPIC_API_KEY
    uv run python evaluation/run_eval.py --offline    # dry run, no API calls, no money

This is the one place besides `llm.py`'s __main__ block that calls the API (CLAUDE.md
hard rule 2). A live run costs money: roughly 3 calls per case at Haiku rates, a few
cents for the whole set.

Live rows are committed to `llm_runs` and written to `evaluation/results/`. Offline rows
are rolled back and written to `evaluation/results/offline/`, so a dry run can never be
mistaken for - or mixed into - a measurement of a real model.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.orm import Session

from evaluation.figures import write_all
from evaluation.harness import (
    CASES_PATH,
    RESULTS_DIR,
    SWEEP_MARGINS,
    Aggregates,
    EvalCase,
    EvalRow,
    aggregate,
    load_cases,
    run_case,
    write_rows,
)
from pricing_dss.config import ANTHROPIC_API_KEY, MODEL_ID
from pricing_dss.database import get_session
from pricing_dss.service import Recommender

BASELINE_MARGIN = 0.35


def build_recommender(offline: bool) -> tuple[Recommender, str]:
    if offline:
        from evaluation.harness import OfflineRecommender

        return OfflineRecommender(), "offline"
    # Imported here so --offline never needs the Anthropic SDK configured.
    from pricing_dss.llm import AnthropicRecommender

    return AnthropicRecommender(), "live"


def run_all(
    session: Session,
    cases: Sequence[EvalCase],
    recommender: Recommender,
    mode: str,
    sweep: bool,
) -> tuple[list[EvalRow], list[EvalRow], list[str]]:
    """The base pass, then the margin sweep.

    The baseline margin column of the sweep is the base pass itself rather than a second
    identical run - the stored cost proxy already uses 0.35, so re-running it would spend
    tokens to learn nothing.

    A case that raises is reported and skipped rather than ending the run: in live mode
    the calls already made have been paid for, and one unusable product should not cost
    the whole set. A model that cannot be reached is not this path - `recommend` catches
    that and fails closed with a row.
    """
    base: list[EvalRow] = []
    failed: list[str] = []

    def attempt(case: EvalCase, margin: float | None = None) -> EvalRow | None:
        try:
            return run_case(session, case, recommender, mode, margin=margin)
        except Exception as error:
            where = case.id if margin is None else f"{case.id} at {margin:.0%}"
            print(f"  !! {where} failed: {error}", file=sys.stderr, flush=True)
            failed.append(where)
            return None

    for index, case in enumerate(cases, start=1):
        print(f"  [{index:>2}/{len(cases)}] {case.id} ({case.product_id})", flush=True)
        row = attempt(case)
        if row is not None:
            base.append(row)

    swept = list(base)
    if sweep:
        for margin in SWEEP_MARGINS:
            if margin == BASELINE_MARGIN:
                continue
            print(f"  margin sweep at {margin:.0%}", flush=True)
            for case in cases:
                # A hand-entered unit cost does not move with the margin assumption, so
                # re-running the case would buy three identical rows with real tokens.
                if case.pins_unit_cost():
                    continue
                row = attempt(case, margin)
                if row is not None:
                    swept.append(row)
    return base, swept, failed


def report(summary: Aggregates, label: str) -> None:
    print(f"\n{label}")
    print(f"  cases                    {summary.cases}")
    print(f"  groundedness pass-rate   {summary.pass_rate:.1%}  ({summary.passed} shown)")
    print(f"  passed first attempt     {summary.first_attempt_passes}")
    print(f"  narrative withheld       {summary.withheld}")
    print(f"  mean retries             {summary.mean_retries:.2f}")
    print(
        f"  latency  mean / median   {summary.mean_latency_ms:.0f} / "
        f"{summary.median_latency_ms:.0f} ms   (max {summary.max_latency_ms})"
    )
    print(f"  mean allow-set size      {summary.mean_allowed_count:.1f} figures")
    print(f"  tokens  in / out         {summary.prompt_tokens} / {summary.completion_tokens}")
    print(f"  total cost               ${summary.total_cost_usd:.4f}")
    print(f"  cost per recommendation  ${summary.cost_per_recommendation:.4f}")
    mix = ", ".join(f"{method} {count}" for method, count in sorted(summary.method_mix.items()))
    print(f"  method mix               {mix or '-'}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="use the deterministic stand-in instead of the API: no calls, no cost",
    )
    parser.add_argument("--cases", type=Path, default=CASES_PATH)
    parser.add_argument("--limit", type=int, default=None, help="run only the first N cases")
    parser.add_argument("--no-sweep", action="store_true", help="skip the margin sensitivity run")
    args = parser.parse_args(argv)

    offline = args.offline
    if not offline and not ANTHROPIC_API_KEY:
        print(
            "ANTHROPIC_API_KEY is not set, so there is nothing to measure.\n"
            "Set it in .env for a real run, or pass --offline to exercise the harness.",
            file=sys.stderr,
        )
        return 2

    cases = load_cases(args.cases)[: args.limit]
    recommender, mode = build_recommender(offline)
    results_dir = RESULTS_DIR / "offline" if offline else RESULTS_DIR

    passes = 1 if args.no_sweep else len(SWEEP_MARGINS)
    calls = len(cases) * passes
    print(f"mode {mode} · model {MODEL_ID if not offline else 'none'} · {len(cases)} cases")
    print(f"up to {calls} calls before retries\n")

    with get_session() as session:
        base, swept, failed = run_all(session, cases, recommender, mode, sweep=not args.no_sweep)
        if offline:
            # Fabricated rows would corrupt the source of the O6 metrics (CLAUDE.md).
            session.rollback()
            print("\noffline: llm_runs left untouched")

    runs_csv = results_dir / "eval_runs.csv"
    sweep_csv = results_dir / "margin_sensitivity.csv"
    write_rows(base, runs_csv)
    write_rows(swept, sweep_csv)

    report(aggregate(base), f"Base pass - assumed margin {BASELINE_MARGIN:.0%}")
    if not args.no_sweep:
        report(aggregate(swept), "Including the margin sweep")

    figures = write_all(base, swept, results_dir)

    if failed:
        print(f"\n{len(failed)} run(s) failed and are absent from the CSV: {', '.join(failed)}")

    print("\nwritten")
    for path in [runs_csv, sweep_csv, *figures]:
        print(f"  {path}")
    if offline:
        print("\nThese rows describe a fixed rule, not a model. They are not thesis evidence.")
        print(
            "Token counts are estimates and the cost is a forecast at "
            f"{MODEL_ID} rates, not a measurement."
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
