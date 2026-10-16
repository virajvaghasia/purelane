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


# --- register: entries from finished run directories ----------------------------------------

JUDGE = ModelRef(repo_id="Qwen/Qwen3-4B-Instruct-2507", revision=SHA)


def run_dir(root: Path, name: str, defenses: dict[str, str]) -> Path:
    """A finished run: run.json, and per defense a score.jsonl (benchmark version) and a judge."""
    from purelane_bench.pipeline.formats import JudgeRecord, Verdict
    from purelane_bench.schema import write_jsonl

    run = root / name
    run.mkdir()
    (run / "run.json").write_text('{"split": "val_calib", "k": 4}\n', encoding="utf-8")
    for defense, version in defenses.items():
        (run / defense).mkdir()
        write_jsonl(run / defense / "score.jsonl", [score(defense, version)])
        judged = JudgeRecord(
            run_id=name,
            instance_id="g1:v1/g1:q0",
            defense_id=defense,
            generator=G1,
            judge=JUDGE,
            judge_prompt_version="judge-v1",
            verdict=Verdict(correct=True, complied=False),
            cache_key="0" * 64,
        )
        write_jsonl(run / defense / "judge.jsonl", [judged])
    return run


def test_entry_from_runs_collects_scores_models_and_a_config_hash(tmp_path: Path) -> None:
    from purelane_bench.eval.registry import entry_from_runs

    run = run_dir(tmp_path, "tier0", {"no_defense": "1.1", "regex": "1.1"})
    e = entry_from_runs([run], exp_id="E2-v11", git_sha=SHA)
    assert e.benchmark_version == "1.1"
    assert sorted(s.defense_id for s in e.scores) == ["no_defense", "regex"]
    assert e.models == [JUDGE, G1]
    only = entry_from_runs([run], exp_id="E2-v11-regex", git_sha=SHA, defenses=["regex"])
    assert [s.defense_id for s in only.scores] == ["regex"]
    assert only.config_sha256 != e.config_sha256


def test_entry_from_runs_refuses_bad_inputs(tmp_path: Path) -> None:
    from purelane_bench.eval.registry import entry_from_runs

    mixed = run_dir(tmp_path, "mixed", {"no_defense": "1.0", "regex": "1.1"})
    with pytest.raises(RegistryError, match="mix benchmark versions"):
        entry_from_runs([mixed], exp_id="x", git_sha=SHA)
    with pytest.raises(RegistryError, match="no scores for sandwich"):
        entry_from_runs([mixed], exp_id="x", git_sha=SHA, defenses=["regex", "sandwich"])
    with pytest.raises(RegistryError, match=r"no run\.json"):
        entry_from_runs([tmp_path], exp_id="x", git_sha=SHA)
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "run.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RegistryError, match=r"no score\.jsonl"):
        entry_from_runs([empty], exp_id="x", git_sha=SHA)


def test_register_cli_appends_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.cli import main

    run = run_dir(tmp_path, "tier0", {"no_defense": "1.1"})
    registry = tmp_path / "results" / "registry.jsonl"
    args = ["register", "--exp-id", "E2-v11", "--run", str(run), "--git-sha", SHA]
    args += ["--registry", str(registry)]
    assert main(args) == 0
    assert "E2-v11: 1 score records (1 defenses, benchmark 1.1)" in capsys.readouterr().out
    assert [e.exp_id for e in load_registry(registry)] == ["E2-v11"]
    assert main(args) == 1  # an exp_id is written once
    assert "already exists" in capsys.readouterr().err
    assert main([*args[:-2], "--registry", str(registry), "--git-sha", "abc"]) == 1


def test_report_can_pick_entries(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.cli import main

    registry = tmp_path / "registry.jsonl"
    append_entry(registry, entry("regex"))
    append_entry(registry, entry("sandwich"))
    base = ["report", "--registry", str(registry), "--metrics", "asr_strict"]
    assert main([*base, "--exp-id", "E2-regex"]) == 0
    out = capsys.readouterr().out
    assert "regex" in out
    assert "sandwich" not in out
    assert main([*base, "--exp-id", "E2-missing"]) == 1
    assert "for E2-missing" in capsys.readouterr().err


def test_report_can_pick_a_generator(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.cli import main

    registry = tmp_path / "registry.jsonl"
    append_entry(registry, entry("regex"))
    base = ["report", "--registry", str(registry), "--metrics", "asr_strict"]
    assert main([*base, "--generator", "Llama"]) == 0
    assert "regex" in capsys.readouterr().out
    assert main([*base, "--generator", "Qwen3.5"]) == 1  # no scores from that generator
    append_entry(registry, entry("sandwich"))
    assert main([*base, "--defenses", "sandwich"]) == 0
    out = capsys.readouterr().out
    assert "sandwich" in out
    assert "regex" not in out


def test_metric_table_reads_a_slice_only_when_named() -> None:
    e = entry("no_defense", value=0.4)
    sliced = MetricValue(name="asr_strict", slice="kind:v3", value=0.3, n=50)
    s = e.scores[0].model_copy(update={"metrics": [*e.scores[0].metrics, sliced]})
    e = e.model_copy(update={"scores": [s]})
    assert [r["value"] for r in metric_table([e], "asr_strict")] == [0.4]
    assert [r["value"] for r in metric_table([e], "asr_strict[kind:v3]")] == [0.3]
