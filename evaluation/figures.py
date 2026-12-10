"""Static PNG figures for the evaluation chapter.

Matplotlib rather than Plotly, which the app uses: Plotly's image export needs a
headless Chrome that is not installed here, and a figure that only renders in a browser
is not reproducible evidence. Colours are the same validated two-slot scheme as
`pricing_dss/charts.py` - one data hue plus a neutral - so the thesis figures and the
running app do not look like two different projects.

Every figure is a function of the rows the harness already wrote, so a figure can always
be regenerated from a committed CSV without re-running the model.
"""

from collections.abc import Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from evaluation.harness import EvalRow  # noqa: E402

DATA = "#2a78d6"
CONTEXT = "#898781"
MUTED = "#52514e"
GRID = "#e1e0d9"
DPI = 200

METHOD_LABELS = {
    "cost_plus": "Cost-plus",
    "competitor_based": "Competitor",
    "value_based": "Value-based",
    "dynamic": "Dynamic",
}


def _counts(ax: plt.Axes, values: list[int]) -> None:
    """Whole runs on the y axis. Matplotlib's default ticks would offer half a run."""
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylim(0, max(values + [1]) * 1.18)


def _style(ax: plt.Axes, title: str, ylabel: str) -> None:
    ax.set_title(title, color=MUTED, fontsize=11, loc="left", pad=12)
    ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)


def _save(fig: plt.Figure, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def groundedness_outcomes(rows: Sequence[EvalRow], path: Path) -> Path:
    """What the groundedness check did: accepted, accepted after a corrective retry, or
    withheld the narrative. The fail-closed guarantee made visible."""
    first = sum(1 for row in rows if not row.withheld and row.retries == 0)
    retried = sum(1 for row in rows if not row.withheld and row.retries > 0)
    withheld = sum(1 for row in rows if row.withheld)

    labels = ["Passed\nfirst attempt", "Passed\nafter retry", "Narrative\nwithheld"]
    values = [first, retried, withheld]

    fig, ax = plt.subplots(figsize=(6, 3.4))
    bars = ax.bar(labels, values, color=[DATA, DATA, CONTEXT], width=0.55)
    ax.bar_label(bars, color=MUTED, fontsize=9, padding=3)
    _style(ax, f"Groundedness outcomes across {len(rows)} runs", "Runs")
    _counts(ax, values)
    return _save(fig, path)


def method_mix(rows: Sequence[EvalRow], path: Path) -> Path:
    """Which of the four deterministic methods the model actually selected."""
    counts = {method: 0 for method in METHOD_LABELS}
    for row in rows:
        if not row.withheld and row.selected_method in counts:
            counts[row.selected_method] += 1

    labels = [METHOD_LABELS[method] for method in counts]
    values = list(counts.values())

    fig, ax = plt.subplots(figsize=(6, 3.4))
    bars = ax.bar(labels, values, color=DATA, width=0.55)
    ax.bar_label(bars, color=MUTED, fontsize=9, padding=3)
    _style(ax, "Method selected, over the shown narratives", "Runs")
    _counts(ax, values)
    return _save(fig, path)


def _place_labels(ax: plt.Axes, labels: list[tuple[float, float, str]]) -> None:
    """Write each label beside its line, nudged apart where two lines start together.

    Without this, two cases that move by a similar amount print their names on top of
    each other and neither is readable.
    """
    if not labels:
        return
    span = max(abs(y) for y, _, _ in labels) or 1.0
    gap = span * 0.07
    placed = float("-inf")
    for y, x, text in sorted(labels):
        at = max(y, placed + gap)
        ax.annotate(
            text,
            (x, at),
            xytext=(5, 0),
            textcoords="offset points",
            color=DATA,
            fontsize=8,
            va="center",
            ha="left",
        )
        placed = at


def margin_sensitivity(rows: Sequence[EvalRow], path: Path, baseline: float = 0.35) -> Path:
    """How far the recommended price moves when the assumed margin moves.

    One line per case. A case whose *selected method* changed with the margin is drawn
    in the data hue; the rest are neutral, because a price that drifts while the method
    holds is a much weaker finding than a recommendation that flips.
    """
    by_case: dict[str, dict[float, EvalRow]] = {}
    for row in rows:
        if not row.withheld and row.recommended_price is not None:
            by_case.setdefault(row.case_id, {})[row.assumed_margin] = row

    margins = sorted({row.assumed_margin for row in rows})
    fig, ax = plt.subplots(figsize=(6.5, 4))

    plotted = flipped = 0
    labels: list[tuple[float, float, str]] = []
    for case_id, per_margin in sorted(by_case.items()):
        base = per_margin.get(baseline)
        if base is None or base.recommended_price in (None, 0) or len(per_margin) < 2:
            continue
        points = sorted(per_margin.items())
        xs = [margin for margin, _ in points]
        ys = [
            ((row.recommended_price or 0.0) / (base.recommended_price or 1.0) - 1) * 100
            for _, row in points
        ]
        changed = len({row.selected_method for _, row in points}) > 1
        flipped += changed
        plotted += 1
        ax.plot(
            xs,
            ys,
            color=DATA if changed else CONTEXT,
            linewidth=1.8 if changed else 1.0,
            alpha=1.0 if changed else 0.65,
            marker="o",
            markersize=3.5,
            zorder=3 if changed else 2,
        )
        if changed:
            # Named on the line rather than in a legend: every flipped line shares one
            # colour, so a legend would show three identical swatches.
            labels.append((ys[0], xs[0], case_id))

    _place_labels(ax, labels)
    ax.axhline(0, color=MUTED, linewidth=0.9)
    ax.set_xticks(margins)
    ax.set_xticklabels([f"{margin:.0%}" for margin in margins])
    ax.set_xlabel("Assumed gross margin behind the cost proxy", color=MUTED, fontsize=9)
    _style(
        ax,
        f"Recommended price vs the {baseline:.0%} baseline"
        f" - {plotted} cases, method changed in {flipped}",
        "Change in recommended price (%)",
    )
    excluded = len({row.case_id for row in rows}) - plotted
    if excluded:
        # Usually a case with a hand-entered unit cost, which the margin cannot move.
        ax.annotate(
            f"{excluded} case(s) excluded: no price at every margin",
            (0.0, -0.22),
            xycoords="axes fraction",
            color=CONTEXT,
            fontsize=8,
        )
    return _save(fig, path)


def write_all(
    base_rows: Sequence[EvalRow], sweep_rows: Sequence[EvalRow], directory: Path
) -> list[Path]:
    return [
        groundedness_outcomes(base_rows, directory / "fig1_groundedness_outcomes.png"),
        method_mix(base_rows, directory / "fig2_method_mix.png"),
        margin_sensitivity(sweep_rows, directory / "fig3_margin_sensitivity.png"),
    ]
