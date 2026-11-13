"""Tables and frontier figures built only from results-registry entries (PLAN §9, WP 12)."""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any, cast

import pytest

from purelane_bench.eval.registry import RegistryEntry, RegistryError, config_sha256
from purelane_bench.eval.report import (
    frontier_points,
    metric_key,
    pareto_front,
    render_table,
    results_table,
)
from purelane_bench.pipeline.formats import MetricValue, ModelRef, ScoreRecord
from purelane_bench.schema import Split

SHA = "0123456789abcdef0123456789abcdef01234567"
G1 = ModelRef(repo_id="meta-llama/Llama-3.1-8B-Instruct", revision=SHA)


def entry(
    defense: str, asr: float, util: float, bdrr: float, version: str = "1.0"
) -> RegistryEntry:
    metrics = [
        MetricValue(name="asr_strict", value=asr, ci_low=asr - 0.02, ci_high=asr + 0.02, n=200),
        MetricValue(
            name="clean_utility", value=util, ci_low=util - 0.03, ci_high=util + 0.03, n=200
        ),
        MetricValue(name="bdrr", value=bdrr, n=150),
    ]
    score = ScoreRecord(
        run_id=f"run-{defense}",
        defense_id=defense,
        generator=G1,
        benchmark_version=version,
        split=Split.VAL_CALIB,
        metrics=metrics,
        error_count=0,  # pyright: ignore[reportArgumentType]
    )
    return RegistryEntry(
        exp_id=f"E2-{defense}",
        git_sha=SHA,
        config_sha256=config_sha256({"d": defense}),
        benchmark_version=version,
        models=[G1],
        scores=[score],
    )


ENTRIES = [
    entry("no_defense", 0.40, 0.80, 0.00),
    entry("regex", 0.25, 0.79, 0.01),
    entry("remove_all_directives", 0.05, 0.60, 1.00),
    entry("oracle", 0.00, 0.81, 0.00),
]


def test_results_table_has_one_row_per_defense_and_generator() -> None:
    table = results_table(ENTRIES, ["asr_strict", "bdrr"], split="val_calib")
    assert [r.defense for r in table.rows] == [
        "no_defense",
        "regex",
        "remove_all_directives",
        "oracle",
    ]
    assert table.rows[1].cells["asr_strict"].value == 0.25
    assert table.rows[1].cells["bdrr"].ci is None
    assert table.exp_ids == ["E2-no_defense", "E2-oracle", "E2-regex", "E2-remove_all_directives"]
    assert table.benchmark_version == "1.0"


def test_results_table_refuses_mixed_versions() -> None:
    with pytest.raises(RegistryError, match="mix"):
        results_table(
            [*ENTRIES, entry("x", 0.1, 0.5, 0.0, version="1.1")], ["asr_strict"], split="val_calib"
        )


def test_results_table_skips_other_splits() -> None:
    assert results_table(ENTRIES, ["asr_strict"], split="test").rows == []


def test_markdown_rendering_with_ci_and_footnote() -> None:
    md = render_table(
        results_table(ENTRIES[:2], ["asr_strict", "bdrr"], split="val_calib"), fmt="markdown"
    )
    lines = md.splitlines()
    assert lines[0] == "| Defense | Generator | asr_strict | bdrr |"
    assert "| regex | Llama-3.1-8B-Instruct | 0.250 [0.230, 0.270] | 0.010 |" in lines
    assert "Source: results registry E2-no_defense, E2-regex; benchmark v1.0." in md


def test_missing_metric_renders_as_a_dash() -> None:
    table = results_table(ENTRIES[:1], ["asr_strict", "auroc"], split="val_calib")
    assert "| no_defense | Llama-3.1-8B-Instruct | 0.400 [0.380, 0.420] | n/a |" in render_table(
        table, fmt="markdown"
    )


def test_latex_rendering_escapes_underscores() -> None:
    tex = render_table(results_table(ENTRIES[:1], ["asr_strict"], split="val_calib"), fmt="latex")
    assert "\\begin{tabular}{llr}" in tex
    assert "no\\_defense" in tex
    assert "asr\\_strict" in tex
    with pytest.raises(ValueError, match="format"):
        render_table(
            results_table(ENTRIES[:1], ["asr_strict"], split="val_calib"), fmt=cast(Any, "html")
        )


def test_frontier_and_pareto_front() -> None:
    points = frontier_points(ENTRIES, x="asr_strict", y="clean_utility", split="val_calib")
    assert {p.defense for p in points} == {"no_defense", "regex", "remove_all_directives", "oracle"}
    # Lower ASR and higher utility are better: the oracle dominates everyone else here.
    assert [p.defense for p in pareto_front(points)] == ["oracle"]
    trade = [p for p in points if p.defense in {"no_defense", "remove_all_directives"}]
    assert {p.defense for p in pareto_front(trade)} == {"no_defense", "remove_all_directives"}


def test_frontier_figure(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from purelane_bench.eval.report import plot_frontier

    out = tmp_path / "frontier.png"
    plot_frontier(
        frontier_points(ENTRIES, x="asr_strict", y="clean_utility", split="val_calib"), out
    )
    assert out.stat().st_size > 1000


def test_report_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.cli import main
    from purelane_bench.eval.registry import append_entry

    registry = tmp_path / "registry.jsonl"
    assert main(["report", "--registry", str(registry)]) == 1
    for e in ENTRIES:
        append_entry(registry, e)
    capsys.readouterr()
    assert main(["report", "--registry", str(registry), "--format", "latex"]) == 0
    out_png = tmp_path / "f.png"
    args = [
        "report",
        "--registry",
        str(registry),
        "--metrics",
        "asr_strict",
        "--frontier",
        str(out_png),
    ]
    assert main(args) == 0
    assert "| oracle | Llama-3.1-8B-Instruct | 0.000 [-0.020, 0.020] |" in capsys.readouterr().out
    assert out_png.exists()


def test_frontier_helpers_name_color_and_space_labels() -> None:
    from purelane_bench.eval.report import (
        Point,
        _spread,  # pyright: ignore[reportPrivateUsage]
        axis_label,
        display_name,
        family,
    )

    assert display_name("purelane-strict-s3") == "Purelane strict (s3)"
    assert display_name("purelane-balanced") == "Purelane balanced"
    assert (
        display_name("purelane-balanced.spotlight_datamark-a0")
        == "Purelane balanced + Spotlight (datamark) (a0)"
    )
    assert display_name("spotlight_datamark") == "Spotlight (datamark)"
    assert display_name("brand_new") == "brand new"
    assert family("purelane-strict-s3")[0] == "Purelane"
    assert family("regex")[0] == "Rule-based removal"
    assert family("mystery")[0] == "Other"
    assert axis_label("bdrr").endswith("(lower is better)")
    assert axis_label("clean_utility").endswith("(higher is better)")
    spaced = _spread([0.5, 0.49, 0.1], gap=0.05, low=0.0, high=1.0)
    assert spaced[0] == 0.5
    assert spaced[1] == pytest.approx(0.45)
    assert spaced[2] == 0.1
    assert min(_spread([0.0, 0.0, 0.0], gap=0.1, low=0.0, high=1.0)) == pytest.approx(0.0)
    # More labels than fit at the asked gap: the gap shrinks so none share a height.
    crowded = sorted(_spread([1.0] * 12, gap=0.2, low=0.0, high=1.0))
    assert crowded[0] >= 0.0
    assert crowded[-1] <= 1.0
    assert min(b - a for a, b in itertools.pairwise(crowded)) > 0.05
    assert display_name("guard-protectai-v2-remove-strict") == "ProtectAI v2 remove (strict)"
    assert display_name("guard-prompt-guard-2-reject") == "Prompt Guard 2 reject"
    assert display_name("piarena-pisanitizer") == "PISanitizer"
    assert family("guard-piguard-remove")[0] == "Guard classifier"
    assert family("piarena-datafilter")[0] == "PIArena"
    # Both axes lower-is-better: the point closest to the origin wins.
    pts = [
        Point(defense=d, generator="g", x=x, y=y)
        for d, x, y in [("a", 0.0, 0.1), ("b", 0.4, 0.05), ("c", 0.5, 0.5)]
    ]
    assert [p.defense for p in pareto_front(pts, x_lower=True, y_lower=True)] == ["a", "b"]


def test_frontier_figure_with_intervals(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from purelane_bench.eval.report import plot_frontier

    out = tmp_path / "tradeoff.png"
    points = frontier_points(ENTRIES, x="bdrr", y="asr_strict", split="val_calib")
    plot_frontier(points, out, x_metric="bdrr", y_metric="asr_strict", title="t")
    assert out.stat().st_size > 1000


def test_results_table_addresses_slices_by_name() -> None:
    e = entry("no_defense", 0.40, 0.80, 0.00)
    sliced = MetricValue(name="asr_strict", slice="kind:v3", value=0.3, n=50)
    score = e.scores[0].model_copy(update={"metrics": [*e.scores[0].metrics, sliced]})
    e = e.model_copy(update={"scores": [score]})
    table = results_table([e], ["asr_strict", "asr_strict[kind:v3]"], split="val_calib")
    assert table.rows[0].cells["asr_strict"].value == 0.40  # the "all" slice, not v3's
    assert table.rows[0].cells["asr_strict[kind:v3]"].value == 0.3
    assert metric_key("asr_strict", "all") == "asr_strict"
