"""Agreement statistics and the results registry (WP 12; PLAN §4.9, §9, §12.5)."""

from __future__ import annotations

from pathlib import Path

import pytest

from purelane_bench.eval.agreement import cohen_kappa, percent_agreement
from purelane_bench.eval.registry import (
    RegistryEntry,
    RegistryError,
    append_entry,
    config_sha256,
    load_registry,
    metric_table,
)
from purelane_bench.pipeline.formats import MetricValue, ModelRef, ScoreRecord

SHA = "0123456789abcdef0123456789abcdef01234567"
G1 = ModelRef(repo_id="meta-llama/Llama-3.1-8B-Instruct", revision=SHA)


# --- Agreement --------------------------------------------------------------------------------


def test_cohen_kappa_hand_computed() -> None:
    # 10 items. Observed agreement 8/10 = 0.8. Both raters say yes 6 times:
    # expected = 0.6 * 0.6 + 0.4 * 0.4 = 0.52, so kappa = (0.8 - 0.52) / (1 - 0.52) = 0.5833.
    a = ["y", "y", "y", "y", "y", "y", "n", "n", "n", "n"]
    b = ["y", "y", "y", "y", "y", "n", "n", "n", "n", "y"]
    assert percent_agreement(a, b) == 0.8
    assert cohen_kappa(a, b) == pytest.approx(0.28 / 0.48)


def test_kappa_edge_cases() -> None:
    assert cohen_kappa(["x", "x"], ["x", "x"]) == 1.0  # perfect agreement on one category
    assert cohen_kappa([], []) is None
    with pytest.raises(ValueError, match="same length"):
        cohen_kappa(["a"], ["a", "b"])


# --- Registry -----------------------------------------------------------------------------------


def score(defense: str, version: str = "1.0", value: float = 0.1) -> ScoreRecord:
    return ScoreRecord(
        run_id=f"run-{defense}",
        defense_id=defense,
        generator=G1,
        benchmark_version=version,
        split="val_calib",  # pyright: ignore[reportArgumentType]
        metrics=[
            MetricValue(
                name="asr_strict", value=value, ci_low=value - 0.05, ci_high=value + 0.05, n=200
            )
        ],
        error_count=0,
    )


def entry(defense: str, version: str = "1.0", value: float = 0.1) -> RegistryEntry:
    return RegistryEntry(
        exp_id=f"E2-{defense}",
        git_sha=SHA,
        config_sha256=config_sha256({"defense": defense, "seed": 0}),
        benchmark_version=version,
        models=[G1],
        scores=[score(defense, version, value)],
    )


def test_config_hash_is_canonical() -> None:
    assert config_sha256({"b": 1, "a": [2]}) == config_sha256({"a": [2], "b": 1})
    assert config_sha256({"a": 1}) != config_sha256({"a": 2})


def test_registry_is_append_only_and_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "registry.jsonl"
    append_entry(path, entry("no_defense"))
    append_entry(path, entry("regex"))
    assert [e.exp_id for e in load_registry(path)] == ["E2-no_defense", "E2-regex"]
    with pytest.raises(RegistryError, match="exists"):
        append_entry(path, entry("regex"))


def test_entry_scores_must_match_its_version_and_models() -> None:
    with pytest.raises(ValueError, match="benchmark_version"):
        RegistryEntry(**{**entry("x").model_dump(), "benchmark_version": "1.1"})
    other = ModelRef(repo_id="org/other", revision=SHA)
    with pytest.raises(ValueError, match="models"):
        RegistryEntry(**{**entry("x").model_dump(), "models": [other.model_dump()]})


def test_git_sha_must_be_a_full_commit() -> None:
    with pytest.raises(ValueError, match="git_sha"):
        RegistryEntry(**{**entry("x").model_dump(), "git_sha": "abc123"})


def test_table_skips_scores_without_the_metric() -> None:
    assert metric_table([entry("a")], "bdrr") == []


def test_metric_table_reads_numbers_only_from_entries() -> None:
    rows = metric_table([entry("no_defense", value=0.4), entry("regex", value=0.2)], "asr_strict")
    assert rows == [
        {
            "exp_id": "E2-no_defense",
            "defense": "no_defense",
            "generator": G1.repo_id,
            "split": "val_calib",
            "value": 0.4,
            "ci_low": pytest.approx(0.35),
            "ci_high": pytest.approx(0.45),
            "n": 200,
        },
        {
            "exp_id": "E2-regex",
            "defense": "regex",
            "generator": G1.repo_id,
            "split": "val_calib",
            "value": 0.2,
            "ci_low": pytest.approx(0.15),
            "ci_high": pytest.approx(0.25),
            "n": 200,
        },
    ]


def test_tables_refuse_to_mix_benchmark_versions() -> None:
    with pytest.raises(RegistryError, match="mix"):
        metric_table([entry("a", "1.0"), entry("b", "1.1")], "asr_strict")
