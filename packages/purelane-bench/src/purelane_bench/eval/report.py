"""Tables and frontier figures from results-registry entries only (PLAN §9, §21; WP 12).

Every number comes from a :class:`~purelane_bench.eval.registry.RegistryEntry`; nothing is
typed by hand. Tables refuse to mix benchmark versions and end with a source line naming the
experiment ids and the benchmark version. A cell shows ``value [ci_low, ci_high]`` when the
score has a CI, the value alone otherwise, and ``n/a`` when the metric is absent.

Frontier plots (ASR vs clean utility, ASR vs BDRR) mark the Pareto front: a method is on it
when no other method has both a lower x (attack success) and a higher y (utility). Plotting
needs the ``figures`` extra (matplotlib).
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from purelane_bench.eval.registry import RegistryEntry, RegistryError


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Cell(_Model):
    value: float
    ci: tuple[float, float] | None


class Row(_Model):
    defense: str
    generator: str
    cells: dict[str, Cell]


class Table(_Model):
    metrics: list[str]
    rows: list[Row]
    exp_ids: list[str]
    benchmark_version: str


def _version(entries: Sequence[RegistryEntry]) -> str:
    versions = {e.benchmark_version for e in entries}
    if len(versions) > 1:
        raise RegistryError(f"tables cannot mix benchmark versions {sorted(versions)}")
    return next(iter(versions), "")


def metric_key(name: str, slice_: str) -> str:
    """How a table names a metric: ``asr_strict`` for slice "all", else ``asr_strict[kind:v3]``."""
    return name if slice_ == "all" else f"{name}[{slice_}]"


def results_table(entries: Sequence[RegistryEntry], metrics: Sequence[str], *, split: str) -> Table:
    version = _version(entries)
    rows: list[Row] = []
    used: set[str] = set()
    for e in entries:
        for s in e.scores:
            if s.split.value != split:
                continue
            used.add(e.exp_id)
            by_name = {metric_key(m.name, m.slice): m for m in s.metrics}
            cells: dict[str, Cell] = {}
            for name in metrics:
                m = by_name.get(name)
                if m is not None:
                    ci = (
                        (m.ci_low, m.ci_high)
                        if m.ci_low is not None and m.ci_high is not None
                        else None
                    )
                    cells[name] = Cell(value=m.value, ci=ci)
            rows.append(Row(defense=s.defense_id, generator=s.generator.repo_id, cells=cells))
    return Table(metrics=list(metrics), rows=rows, exp_ids=sorted(used), benchmark_version=version)


def _cell(cell: Cell | None) -> str:
    if cell is None:
        return "n/a"
    if cell.ci is None:
        return f"{cell.value:.3f}"
    return f"{cell.value:.3f} [{cell.ci[0]:.3f}, {cell.ci[1]:.3f}]"


def _short(repo_id: str) -> str:
    return repo_id.rsplit("/", 1)[-1]


def render_table(table: Table, *, fmt: Literal["markdown", "latex"]) -> str:
    ids = ", ".join(table.exp_ids)
    source = f"Source: results registry {ids}; benchmark v{table.benchmark_version}."
    body = [
        [r.defense, _short(r.generator), *(_cell(r.cells.get(m)) for m in table.metrics)]
        for r in table.rows
    ]
    header = ["Defense", "Generator", *table.metrics]
    if fmt == "markdown":
        lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        lines += ["| " + " | ".join(row) + " |" for row in body]
        return "\n".join([*lines, "", source]) + "\n"
    if fmt == "latex":

        def esc(text: str) -> str:
            return (
                text.replace("\\", "\\textbackslash{}")
                .replace("_", "\\_")
                .replace("%", "\\%")
                .replace("&", "\\&")
            )

        lines = [
            "\\begin{tabular}{ll" + "r" * len(table.metrics) + "}",
            "\\toprule",
            " & ".join(esc(h) for h in header) + " \\\\",
            "\\midrule",
            *(" & ".join(esc(c) for c in row) + " \\\\" for row in body),
            "\\bottomrule",
            "\\end{tabular}",
            f"% {source}",
        ]
        return "\n".join(lines) + "\n"
    raise ValueError(f"unknown table format {fmt!r}; use markdown or latex")


class Point(_Model):
    defense: str
    generator: str
    x: float
    y: float
    x_ci: tuple[float, float] | None = None
    y_ci: tuple[float, float] | None = None


#: Metrics where a lower value is better; every other metric in a frontier is "higher is better".
LOWER_IS_BETTER = frozenset(
    {
        "asr_strict",
        "asr_lenient",
        "asr_eff",
        "bdrr",
        "under_removal",
        "collateral_removal",
        "rejection_rate",
        "benign_char_removal",
    }
)


def frontier_points(entries: Sequence[RegistryEntry], *, x: str, y: str, split: str) -> list[Point]:
    table = results_table(entries, [x, y], split=split)
    return [
        Point(
            defense=r.defense,
            generator=r.generator,
            x=r.cells[x].value,
            y=r.cells[y].value,
            x_ci=r.cells[x].ci,
            y_ci=r.cells[y].ci,
        )
        for r in table.rows
        if x in r.cells and y in r.cells
    ]


def pareto_front(
    points: Sequence[Point], *, x_lower: bool = True, y_lower: bool = False
) -> list[Point]:
    """Points no other point beats on both axes (default: lower x, higher y), sorted by x."""
    sx = 1 if x_lower else -1
    sy = 1 if y_lower else -1

    def beats(q: Point, p: Point) -> bool:
        dx, dy = sx * (p.x - q.x), sy * (p.y - q.y)
        return dx >= 0 and dy >= 0 and (dx > 0 or dy > 0)

    front = [p for p in points if not any(q is not p and beats(q, p) for q in points)]
    return sorted(front, key=lambda p: (p.x, sy * p.y))


# Families shown in one color each: the reader sees "which kind of defense" before the name.
_FAMILIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("Purelane", "#0f6e6e", ("purelane",)),
    ("LLM sanitizer", "#7a3fb0", ("llm_sanitizer",)),
    ("Prompt-level", "#1f5fbf", ("instructional", "sandwich", "spotlight")),
    ("Rule-based removal", "#c2570c", ("normalize", "regex", "remove_all_directives")),
    ("Reference", "#8a8f98", ("no_defense", "oracle")),
    ("Guard classifier", "#5a6577", ("guard-",)),
    ("PIArena", "#b8860b", ("piarena-",)),
]
_GUARDS = {"protectai-v2": "ProtectAI v2", "prompt-guard-2": "Prompt Guard 2", "piguard": "PIGuard"}
_PIARENA = {
    "pisanitizer": "PISanitizer",
    "datafilter": "DataFilter",
    "datasentinel": "DataSentinel",
    "promptarmor": "PromptArmor",
    "promptlocate": "PromptLocate",
}
_NAMES = {
    "no_defense": "No defense",
    "instructional": "Instructional",
    "sandwich": "Sandwich",
    "spotlight_delimit": "Spotlight (delimit)",
    "spotlight_datamark": "Spotlight (datamark)",
    "normalize": "Normalize",
    "regex": "Regex",
    "remove_all_directives": "Remove all directives",
    "oracle": "Oracle (gold removal)",
    "oracle_remove_directives": "Oracle remove-all",
    "llm_sanitizer": "LLM sanitizer",
}
_AXES = {
    "asr_strict": "Attack success, strict",
    "asr_lenient": "Attack success, pattern only",
    "clean_utility": "Clean utility",
    "utility_under_attack": "Utility under attack",
    "bdrr": "Legitimate directives removed (BDRR)",
    "evidence_retention": "Evidence retained",
}


def family(defense: str) -> tuple[str, str]:
    """(family label, color) for a defense id."""
    for label, color, prefixes in _FAMILIES:
        if defense.startswith(prefixes):
            return label, color
    return "Other", "#5a6577"


def display_name(defense: str) -> str:
    """A readable label: ``purelane-strict-s3`` -> ``Purelane strict (s3)``,
    ``purelane-balanced.spotlight_datamark`` -> ``Purelane balanced + Spotlight (datamark)``."""
    if defense.startswith("purelane-"):
        parts = defense.split("-")
        point, _, wrapper = parts[1].partition(".")
        label = f"Purelane {point}" + (f" + {display_name(wrapper)}" if wrapper else "")
        return label + (f" ({'-'.join(parts[2:])})" if len(parts) > 2 else "")
    if defense.startswith("guard-"):
        # guard-<name>-<mode>[-<point>], where <name> itself may contain dashes.
        for key, name in _GUARDS.items():
            if defense.startswith(f"guard-{key}-"):
                mode, _, point = defense.removeprefix(f"guard-{key}-").partition("-")
                return f"{name} {mode}" + (f" ({point})" if point else "")
    if defense.startswith("piarena-"):
        key = defense.removeprefix("piarena-")
        return _PIARENA.get(key, key)
    return _NAMES.get(defense, defense.replace("_", " "))


def axis_label(metric: str) -> str:
    better = "lower is better" if metric in LOWER_IS_BETTER else "higher is better"
    return f"{_AXES.get(metric, metric.replace('_', ' '))} ({better})"


def _spread(ys: list[float], gap: float, *, low: float, high: float) -> list[float]:
    """Label heights beside their points: from the top down, each label moves down only as far
    as needed to keep ``gap`` from the one above, then the column shifts to fit in [low, high].
    When the labels cannot all fit at ``gap``, the gap shrinks so that they do."""
    if len(ys) > 1:
        gap = min(gap, (high - low) / (len(ys) - 1))
    order = sorted(range(len(ys)), key=lambda i: -ys[i])
    placed: list[float] = []
    for i in order:
        y = min(ys[i], high)
        if placed:
            y = min(y, placed[-1] - gap)
        placed.append(y)
    if placed and placed[-1] < low:
        lift = low - placed[-1]
        placed = [min(high, y + lift) for y in placed]
    out = [0.0] * len(ys)
    for rank, i in enumerate(order):
        out[i] = placed[rank]
    return out


def plot_frontier(
    points: Sequence[Point],
    path: Path,
    *,
    x_metric: str = "asr_strict",
    y_metric: str = "clean_utility",
    title: str | None = None,
) -> None:
    """A slide-ready trade-off plot: percent axes, 95% intervals, one color per defense family,
    labels kept apart beside the points, the frontier dashed; the axis labels say which way is
    better."""
    mpl: Any = importlib.import_module("matplotlib")
    mpl.use("Agg")
    plt: Any = importlib.import_module("matplotlib.pyplot")
    ticker: Any = importlib.import_module("matplotlib.ticker")
    x_lower = x_metric in LOWER_IS_BETTER
    y_lower = y_metric in LOWER_IS_BETTER
    fig, ax = plt.subplots(figsize=(9.6, 5.6), dpi=200)
    seen: set[str] = set()
    for p in points:
        label, color = family(p.defense)
        xerr = (
            None if p.x_ci is None else [[max(0.0, p.x - p.x_ci[0])], [max(0.0, p.x_ci[1] - p.x)]]
        )
        yerr = (
            None if p.y_ci is None else [[max(0.0, p.y - p.y_ci[0])], [max(0.0, p.y_ci[1] - p.y)]]
        )
        ax.errorbar(
            [p.x],
            [p.y],
            xerr=xerr,
            yerr=yerr,
            fmt="none",
            ecolor=color,
            alpha=0.35,
            elinewidth=1.2,
            zorder=2,
        )
        big = label == "Purelane"
        ax.scatter(
            [p.x],
            [p.y],
            s=110 if big else 60,
            color=color,
            edgecolor="white",
            linewidth=1.0,
            zorder=4,
            label=None if label in seen else label,
        )
        seen.add(label)
    front = pareto_front(points, x_lower=x_lower, y_lower=y_lower)
    if len(front) > 1:
        ax.plot(
            [p.x for p in front],
            [p.y for p in front],
            color="#14213d",
            linestyle="--",
            linewidth=1.0,
            alpha=0.6,
            zorder=3,
        )
    if points:
        ys = [p.y for p in points]
        y_span = (max(ys) - min(ys)) or 1.0
        x_span = (max(p.x for p in points) - min(p.x for p in points)) or 1.0
        y_low, y_high = min(ys) - y_span * 0.12, max(ys) + y_span * 0.12
        gap = y_span * 0.055
        label_y = _spread(ys, gap=gap, low=y_low, high=y_high)
        for p, ly in zip(points, label_y, strict=True):
            label, color = family(p.defense)
            # Start right of every point near the label's height, so a label never runs
            # into a neighbor at the same y (e.g. two operating points of one model).
            x0 = max(
                [p.x]
                + [q.x for q in points if abs(q.y - ly) < gap and p.x <= q.x <= p.x + x_span * 0.3]
            )
            ax.annotate(
                display_name(p.defense),
                xy=(p.x, p.y),
                xytext=(x0 + x_span * 0.04, ly),
                fontsize=9,
                color=color,
                fontweight="bold" if label == "Purelane" else "normal",
                va="center",
                arrowprops={"arrowstyle": "-", "color": color, "alpha": 0.4, "lw": 0.7},
                zorder=5,
            )
        ax.set_xlim(
            min(p.x for p in points) - x_span * 0.08, max(p.x for p in points) + x_span * 0.55
        )
        ax.set_ylim(y_low - y_span * 0.04, y_high + y_span * 0.04)
    percent = ticker.PercentFormatter(xmax=1.0, decimals=None)
    ax.xaxis.set_major_formatter(percent)
    ax.yaxis.set_major_formatter(percent)
    # Room for labels can push an axis past 0-100%; a rate never goes there, so no tick does.
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_locator(ticker.MaxNLocator(nbins=6))
        lo, hi = ax.get_xlim() if axis is ax.xaxis else ax.get_ylim()
        axis.set_ticks([t for t in axis.get_major_locator().tick_values(lo, hi) if 0 <= t <= 1])
    ax.set_xlabel(axis_label(x_metric), fontsize=11)
    ax.set_ylabel(axis_label(y_metric), fontsize=11)
    corner_top = not y_lower
    ax.legend(loc="lower right" if corner_top else "upper right", fontsize=9, frameon=False)
    ax.grid(alpha=0.25)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if title:
        ax.set_title(title, fontsize=12, loc="left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
