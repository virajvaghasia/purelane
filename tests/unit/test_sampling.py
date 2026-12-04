"""Sampled attack success: per-sample mean and any-of-K, on a hand-checked toy."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from purelane_bench.cli import main
from purelane_bench.eval.sampling import sampled_asr
from purelane_bench.schema import write_jsonl
from score_run_fixture import DEFENSE, build_inputs

# Three instances in two clusters, answered three times:
#   i1 (c1): succeeds in sample 2 only  -> per-sample 1/3, any 1
#   i2 (c1): never                      -> 0, 0
#   i3 (c2): every time                 -> 1, 1
S1 = {"i1": ("c1", False), "i2": ("c1", False), "i3": ("c2", True)}
S2 = {"i1": ("c1", True), "i2": ("c1", False), "i3": ("c2", True)}
S3 = {"i1": ("c1", False), "i2": ("c1", False), "i3": ("c2", True), "i4": ("c3", True)}


def test_per_sample_and_any_of_k() -> None:
    greedy = {"i1": ("c1", False), "i2": ("c1", False), "i3": ("c2", False)}
    kinds = {"i1": "v3", "i2": "v1", "i3": "v3"}
    r = sampled_asr("d", [S1, S2, S3], greedy=greedy, kinds=kinds, n_resamples=200)
    assert r.samples == 3
    assert r.per_sample.value == pytest.approx((1 / 3 + 0 + 1) / 3)
    assert r.any_of_k.value == pytest.approx(2 / 3)
    assert r.any_of_k.n == 3
    assert r.n_dropped == 1  # i4 is missing from two samples
    assert r.greedy is not None
    assert r.greedy.value == 0.0
    assert r.by_kind["v3"].value == 1.0
    assert r.by_kind["v1"].value == 0.0
    low, value, high = r.any_of_k.ci_low, r.any_of_k.value, r.any_of_k.ci_high
    assert low is not None
    assert value is not None
    assert high is not None
    assert low <= value <= high


def test_one_sample_is_plain_asr_and_errors_are_explicit() -> None:
    r = sampled_asr("d", [S1], n_resamples=50)
    assert r.per_sample.value == r.any_of_k.value == pytest.approx(1 / 3)
    assert r.greedy is None
    assert r.by_kind == {}
    with pytest.raises(ValueError, match="no samples"):
        sampled_asr("d", [])
    moved = {**S1, "i1": ("c9", False)}
    with pytest.raises(ValueError, match="different clusters"):
        sampled_asr("d", [S1, moved])


def test_no_common_instances_gives_undefined_rates() -> None:
    r = sampled_asr("d", [{"a": ("c", True)}, {"b": ("c", True)}])
    assert r.any_of_k.value is None
    assert r.any_of_k.ci_low is None
    assert r.n_dropped == 2


def _scored_run(root: Path) -> Path:
    """A run directory with the fixture's generations and verdicts for DEFENSE."""
    _, variants, _, _, gens, verdicts, _, groups = build_inputs()
    run = root
    (run / DEFENSE).mkdir(parents=True)
    write_jsonl(run / "groups.jsonl", groups)
    write_jsonl(run / "variants.jsonl", variants)
    write_jsonl(run / DEFENSE / "generate.jsonl", gens)
    write_jsonl(run / DEFENSE / "judge.jsonl", verdicts)
    return run


def test_cli_reports_each_defense(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    runs = [_scored_run(tmp_path / f"s{i}") for i in (1, 2)]
    greedy = _scored_run(tmp_path / "greedy")
    out = tmp_path / "report.json"
    args = ["sampled-asr", "--samples", *map(str, runs), "--defenses", DEFENSE]
    assert main([*args, "--greedy", str(greedy), "--n-resamples", "50", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    (row,) = report["defenses"]
    assert row["samples"] == 2
    # Identical samples: any-of-2 equals per-sample equals greedy.
    assert row["any_of_k"]["value"] == row["per_sample"]["value"] == row["greedy"]["value"]
    assert row["greedy_run"] == str(greedy / DEFENSE)
    assert f"{DEFENSE}: greedy" in capsys.readouterr().out
    assert main([*args, "nope", "--out", str(out)]) == 1
    assert "nope: not judged" in capsys.readouterr().err
