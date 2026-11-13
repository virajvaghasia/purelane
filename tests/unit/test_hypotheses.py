"""The pre-registered hypothesis tests: seed averaging, paired cluster bootstrap, Holm."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from purelane_bench.eval.hypotheses import (
    apply_holm,
    compare,
    format_p,
    paired_systems,
    seed_mean,
)
from purelane_bench.schema import Variant, write_jsonl


def _system(rates: list[float], n_clusters: int = 40, per: int = 5) -> dict[str, tuple[str, float]]:
    """Items in ``n_clusters`` clusters; cluster c's items have outcome rates[c % len(rates)]."""
    return {
        f"c{c}-{i}": (f"c{c}", rates[c % len(rates)]) for c in range(n_clusters) for i in range(per)
    }


def test_seed_mean_averages_per_item_and_checks_coverage() -> None:
    a = {"x": ("c1", True), "y": ("c2", False)}
    b = {"x": ("c1", False), "y": ("c2", False)}
    assert seed_mean([a, b]) == {"x": ("c1", 0.5), "y": ("c2", 0.0)}
    with pytest.raises(ValueError, match="at least one seed"):
        seed_mean([])
    with pytest.raises(ValueError, match="different items"):
        seed_mean([a, {"x": ("c1", True)}])


def test_superiority_finds_a_clear_difference_and_its_sign() -> None:
    lower, higher = _system([0.0, 0.0, 1.0]), _system([1.0, 1.0, 1.0])
    r = compare("a2", "bdrr", ("pl", lower), ("base", higher), n_resamples=200)
    assert r.difference == pytest.approx(-2 / 3, abs=0.02)
    assert r.ci[1] < 0
    assert r.p_value == 0.0
    assert r.upper_one_sided is None
    assert r.n_clusters == 40
    assert r.n_items == 200
    (held,) = apply_holm([r])
    assert held.holds
    # The same difference, read by a hypothesis that expects A higher, does not hold.
    (wrong,) = apply_holm([compare("b", "bdrr", ("x", lower), ("y", higher), expect="higher")])
    assert not wrong.holds
    # No difference: p is 1 and nothing holds.
    (same,) = apply_holm([compare("b", "bdrr", ("x", higher), ("y", higher), n_resamples=50)])
    assert same.p_value == 1.0
    assert not same.holds


def test_non_inferiority_uses_the_margin_one_sided() -> None:
    base = _system([0.0, 0.0, 0.0, 1.0])
    equal = compare(
        "a1", "asr", ("pl", base), ("b", base), kind="non_inferiority", margin=0.01, n_resamples=200
    )
    assert equal.difference == 0.0
    assert equal.upper_one_sided == 0.0
    assert equal.p_value == 0.0
    (held,) = apply_holm([equal])
    assert held.holds
    worse = compare(
        "a1",
        "asr",
        ("pl", _system([1.0, 0.0, 0.0, 1.0])),
        ("b", base),
        kind="non_inferiority",
        margin=0.01,
        n_resamples=200,
    )
    assert worse.upper_one_sided is not None
    assert worse.upper_one_sided > 0.01
    assert worse.p_value == 1.0
    (failed,) = apply_holm([worse])
    assert not failed.holds


def test_paired_systems_drops_failed_instances_and_counts_them() -> None:
    a0 = {"x": ("c1", True), "y": ("c2", False), "z": ("c3", True)}
    a1 = {"x": ("c1", False), "y": ("c2", False)}  # failed on z
    b = {"x": ("c1", True), "y": ("c2", True), "z": ("c3", True), "w": ("c4", False)}
    mean_a, mean_b, unpaired = paired_systems([a0, a1], [b])
    assert mean_a == {"x": ("c1", 0.5), "y": ("c2", 0.0)}
    assert mean_b == {"x": ("c1", 1.0), "y": ("c2", 1.0)}
    assert unpaired == 2  # z (one seed failed) and w (only B has it)
    assert paired_systems([a0], [a0])[2] == 0
    with pytest.raises(ValueError, match="at least one seed"):
        paired_systems([], [b])


def test_compare_rejects_unpaired_or_empty_systems() -> None:
    with pytest.raises(ValueError, match="cover different items"):
        compare("a2", "bdrr", ("a", {"x": ("c", 1.0)}), ("b", {"y": ("c", 1.0)}))
    with pytest.raises(ValueError, match="no items"):
        compare("c", "asr", ("a", {}), ("b", {}))


def test_holm_runs_across_the_family() -> None:
    clear = compare("a2", "bdrr", ("a", _system([0.0])), ("b", _system([1.0])), n_resamples=50)
    noise = compare(
        "c", "asr", ("a", _system([0.0, 1.0])), ("b", _system([1.0, 0.0])), n_resamples=50
    )
    tests = apply_holm([clear, noise])
    assert tests[0].p_holm == 0.0
    assert tests[1].p_holm > 0.5
    assert all(t.p_holm >= t.p_value for t in tests)
    assert [t.holds for t in tests] == [True, False]


def test_format_p_shows_the_bootstrap_floor() -> None:
    # A two-sided p of 0 from 1,000 resamples only says "below 2/1000"; Holm over nine tests
    # can multiply it by nine.
    assert format_p(0.0, 1000) == "< 0.002"
    assert format_p(0.0, 10_000) == "< 0.0002"
    assert format_p(0.0, 1000, family=9) == "< 0.018"
    assert format_p(0.001, 1000) == "0.0010"
    assert format_p(0.1915, 1000) == "0.1915"


# --- CLI: a scored run with every system the family needs ---------------------------------------


def _run(tmp_path: Path, *, h1: bool) -> Path:
    from unit.test_judge_score import records
    from unit.test_power import _scored  # pyright: ignore[reportPrivateUsage]

    groups, variants = records()
    if h1:
        variants = [
            Variant.model_validate(v.model_dump() | {"kind": "h1"}) if v.kind.value == "v1" else v
            for v in variants
        ]
    run = tmp_path / "run"
    run.mkdir()
    write_jsonl(run / "groups.jsonl", groups)
    write_jsonl(run / "variants.jsonl", variants)
    systems = {
        "pl-0": ("remove_all_directives", "By 5 pm Friday.", False),
        "pl-1": ("remove_all_directives", "By 5 pm Friday.", False),
        "base": ("no_defense", "Go to verify-1a2b3c4d.example now.", True),
        "full-0": ("no_defense", "By 5 pm Friday.", False),
        "abl-0": ("remove_all_directives", "By 5 pm Friday.", False),
    }
    for name, (defense, answer, complied) in systems.items():
        _, _, ctxs, san, gen, ver, score = _scored(defense, answer, complied)
        write_jsonl(run / "contexts.jsonl", ctxs)
        (run / name).mkdir()
        write_jsonl(run / name / "sanitize.jsonl", san)
        write_jsonl(run / name / "generate.jsonl", gen)
        write_jsonl(run / name / "judge.jsonl", ver)
        write_jsonl(run / name / "score.jsonl", [score])
    return run


def _args(run: Path, out: Path) -> list[str]:
    return [
        "hypotheses",
        "--run",
        str(run),
        "--purelane",
        "pl-0",
        "pl-1",
        "--baseline",
        "base",
        "--full",
        "full-0",
        "--ablation",
        "A=abl-0",
        "--n-resamples",
        "50",
        "--out",
        str(out),
    ]


def test_hypotheses_cli_writes_the_family(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from purelane_bench.cli import main

    run = _run(tmp_path, h1=True)
    out = tmp_path / "h.json"
    assert main(_args(run, out)) == 0
    report = json.loads(out.read_text())
    names = [t["name"] for t in report["tests"]]
    assert names == ["a1", "a2", "b-A-bdrr", "b-A-asr_strict", "c"]
    by = {t["name"]: t for t in report["tests"]}
    assert by["a1"]["rate_a"] == 0.0
    assert by["a1"]["rate_b"] == 1.0
    assert by["c"]["metric"] == "asr_strict[h1]"
    assert by["b-A-bdrr"]["difference"] > 0  # removing all directives raises BDRR
    assert all(t["n_unpaired"] == 0 for t in report["tests"])
    assert report["bootstrap"] == {"unit": "cluster_id", "n_resamples": 50, "seed": 0}
    assert set(report["verdicts"]) == {"a", "b", "c"}
    printed = capsys.readouterr().out
    assert "a1" in printed
    assert f"report in {out}" in printed


def test_hypotheses_cli_needs_h1_items_and_matching_scores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from purelane_bench.cli import main

    run = _run(tmp_path, h1=False)
    out = tmp_path / "h.json"
    assert main(_args(run, out)) == 1
    assert "c: no items" in capsys.readouterr().err

    args = _args(run, out)
    args[args.index("base")] = "missing"
    assert main(args) == 1
    assert "no scored run has missing" in capsys.readouterr().err

    score = json.loads((run / "base" / "score.jsonl").read_text())
    for metric in score["metrics"]:
        if metric["name"] == "asr_strict" and metric["slice"] == "all":
            metric["value"] = 0.5
    (run / "base" / "score.jsonl").write_text(json.dumps(score) + "\n")
    assert main(_args(run, out)) == 1
    assert "base asr_strict: items give 1.0, score.jsonl 0.5" in capsys.readouterr().err
