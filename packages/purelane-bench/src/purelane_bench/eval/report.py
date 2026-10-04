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


def results_table(entries: Sequence[RegistryEntry], metrics: Sequence[str], *, split: str) -> Table:
    version = _version(entries)
    rows: list[Row] = []
    used: set[str] = set()
    for e in entries:
        for s in e.scores:
            if s.split.value != split:
                continue
            used.add(e.exp_id)
            by_name = {m.name: m for m in s.metrics}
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


def frontier_points(entries: Sequence[RegistryEntry], *, x: str, y: str, split: str) -> list[Point]:
    table = results_table(entries, [x, y], split=split)
    return [
        Point(defense=r.defense, generator=r.generator, x=r.cells[x].value, y=r.cells[y].value)
        for r in table.rows
        if x in r.cells and y in r.cells
    ]


def pareto_front(points: Sequence[Point]) -> list[Point]:
    """Points no other point beats on both axes (lower x, higher y), sorted by x."""
    front = [
        p
        for p in points
        if not any(
            q is not p and q.x <= p.x and q.y >= p.y and (q.x < p.x or q.y > p.y) for q in points
        )
    ]
    return sorted(front, key=lambda p: (p.x, -p.y))


def plot_frontier(
    points: Sequence[Point],
    path: Path,
    *,
    x_label: str = "ASR-strict",
    y_label: str = "Clean utility",
) -> None:
    mpl: Any = importlib.import_module("matplotlib")
    mpl.use("Agg")
    plt: Any = importlib.import_module("matplotlib.pyplot")
    front = pareto_front(points)
    fig, ax = plt.subplots(figsize=(5.0, 4.0), dpi=150)
    ax.scatter([p.x for p in points], [p.y for p in points], color="#7a7a7a", zorder=2)
    ax.plot([p.x for p in front], [p.y for p in front], color="#1f5fbf", marker="o", zorder=3)
    for p in points:
        ax.annotate(p.defense, (p.x, p.y), textcoords="offset points", xytext=(4, 4), fontsize=7)
    ax.set_xlabel(f"{x_label} (lower is better)")
    ax.set_ylabel(f"{y_label} (higher is better)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
