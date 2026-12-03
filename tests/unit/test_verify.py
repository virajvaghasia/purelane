"""registry-verify: registered numbers against stored score files, and against a fresh rescore."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from purelane_bench.cli import main
from purelane_bench.eval.registry import RegistryEntry, append_entry, entry_from_runs
from purelane_bench.eval.verify import (
    Status,
    compare,
    snapshot_dir,
    summarize_checks,
    verify,
)
from purelane_bench.pipeline.formats import ErrorRecord, MetricValue, ScoreRecord
from purelane_bench.pipeline.score import score_run, score_stage
from purelane_bench.schema import write_jsonl
from score_run_fixture import DEFENSE, build_inputs

SHA = "a" * 40


def _write_run(root: Path, name: str = "run-1", *, snapshot: bool = True) -> Path:
    """A scored run directory as the pipeline leaves it; returns the defense's stage dir."""
    infos, variants, ctxs, sans, gens, verdicts, _, groups = build_inputs()
    del infos
    run = root / name
    stage = run / DEFENSE
    stage.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"split": "val_calib"}), encoding="utf-8")
    if snapshot:
        write_jsonl(run / "groups.jsonl", groups)
        write_jsonl(run / "variants.jsonl", variants)
        write_jsonl(run / "contexts.jsonl", ctxs)
    write_jsonl(stage / "sanitize.jsonl", sans)
    write_jsonl(stage / "generate.jsonl", gens)
    write_jsonl(stage / "judge.jsonl", verdicts)
    iid = ctxs[0].instance_id
    errors = [
        ErrorRecord(
            run_id="run-1",
            instance_id=iid,
            stage="generate",  # pyright: ignore[reportArgumentType]
            kind="timeout",  # pyright: ignore[reportArgumentType]
            message="slow",
            attempt=attempt,
        )
        for attempt in (1, 2)
    ]
    write_jsonl(stage / "errors.jsonl", errors)
    return stage


def _score(stage: Path, snapshot: Path | None = None) -> list[ScoreRecord]:
    scores = score_stage(stage, benchmark_version="1.0", snapshot=snapshot)
    write_jsonl(stage / "score.jsonl", scores)
    return scores


def _entry(run: Path, exp_id: str = "E-t") -> RegistryEntry:
    return entry_from_runs([run], exp_id=exp_id, git_sha=SHA)


def test_score_stage_is_score_run_on_the_stored_files(tmp_path: Path) -> None:
    stage = _write_run(tmp_path)
    infos, variants, ctxs, sans, gens, verdicts, _, _ = build_inputs()
    expected = score_run(
        infos,
        variants,
        ctxs,
        sans,
        gens,
        verdicts,
        benchmark_version="1.0",
        seed=0,
        error_count=1,  # only the second attempt's failure counts
    )
    assert score_stage(stage, benchmark_version="1.0") == expected


def test_score_stage_reads_a_shared_snapshot(tmp_path: Path) -> None:
    base = _write_run(tmp_path / "a").parent
    copy = _write_run(tmp_path / "b", snapshot=False)
    assert score_stage(copy, benchmark_version="1.0", snapshot=base) == score_stage(
        base / DEFENSE, benchmark_version="1.0"
    )


def test_every_registered_record_matches_and_rescores(tmp_path: Path) -> None:
    stage = _write_run(tmp_path)
    _score(stage)
    entry = _entry(stage.parent)
    checks = verify([entry], [tmp_path])
    assert [c.status for c in checks] == [Status.MATCH] * len(entry.scores)
    assert checks[0].path == stage / "score.jsonl"
    rescored = verify([entry], [tmp_path], rescore=True)
    assert {c.status for c in rescored} == {Status.RESCORED}
    assert summarize_checks(rescored) == {"E-t": {"rescored": len(entry.scores)}}


def test_rescoring_in_parallel_gives_the_same_result(tmp_path: Path) -> None:
    for name in ("run-1", "run-2"):
        _score(_write_run(tmp_path / name))
    entries = [_entry(tmp_path / n / "run-1", n) for n in ("run-1", "run-2")]
    roots = [tmp_path / "run-1", tmp_path / "run-2"]
    serial = verify(entries, roots, rescore=True)
    parallel = verify(entries, roots, rescore=True, jobs=2)
    assert [c.status for c in parallel] == [c.status for c in serial]
    assert {c.status for c in parallel} == {Status.RESCORED}


def test_a_copy_without_a_snapshot_rescores_from_the_run_named_by_run_id(tmp_path: Path) -> None:
    base = _write_run(tmp_path).parent
    copy = _write_run(tmp_path, "run-1-oss", snapshot=False)
    _score(copy, snapshot=base)
    assert snapshot_dir(copy, [tmp_path], "run-1") == base
    checks = verify([_entry(copy.parent)], [tmp_path], rescore=True)
    assert {c.status for c in checks} == {Status.RESCORED}
    assert snapshot_dir(copy, [tmp_path / "elsewhere"], "run-1") is None


def test_a_changed_file_or_a_missing_one_fails(tmp_path: Path) -> None:
    stage = _write_run(tmp_path)
    scores = _score(stage)
    entry = _entry(stage.parent)
    first = scores[0]
    bumped = first.model_copy(update={"error_count": first.error_count + 1})
    write_jsonl(stage / "score.jsonl", [bumped, *scores[1:]])
    checks = verify([entry], [tmp_path])
    assert checks[0].status is Status.DIFFERS
    assert str(stage) in checks[0].detail
    assert checks[0].status.failed
    shutil.rmtree(stage.parent)
    assert {c.status for c in verify([entry], [tmp_path])} == {Status.MISSING}


def test_rescoring_catches_a_number_the_stage_files_no_longer_give(tmp_path: Path) -> None:
    stage = _write_run(tmp_path)
    scores = _score(stage)
    first = scores[0]
    metric = first.metrics[0]
    tampered = first.model_copy(
        update={"metrics": [metric.model_copy(update={"value": 0.123}), *first.metrics[1:]]}
    )
    write_jsonl(stage / "score.jsonl", [tampered, *scores[1:]])
    checks = verify([_entry(stage.parent)], [tmp_path], rescore=True)
    assert checks[0].status is Status.RESCORE_DIFFERS
    assert checks[0].detail.startswith(f"{metric.name} value 0.123 ->")
    assert {c.status for c in checks[1:]} <= {Status.RESCORED}


def test_without_stage_files_the_record_is_reported_not_failed(tmp_path: Path) -> None:
    stage = _write_run(tmp_path)
    _score(stage)
    (stage / "generate.jsonl").unlink()
    checks = verify([_entry(stage.parent)], [tmp_path], rescore=True)
    assert {c.status for c in checks} == {Status.NO_INPUTS}
    assert not any(c.status.failed for c in checks)


def test_a_rescore_without_the_generator_is_a_difference(tmp_path: Path) -> None:
    stage = _write_run(tmp_path)
    _score(stage)
    checks = verify([_entry(stage.parent)], [tmp_path], rescore=True, rescorer=lambda *_: [])
    assert {c.detail for c in checks} == {"rescoring produced no record for this generator"}


def _record(*metrics: MetricValue, errors: int = 0) -> ScoreRecord:
    return ScoreRecord.model_validate(
        {
            "run_id": "r",
            "defense_id": "d",
            "generator": {"repo_id": "org/g", "revision": SHA},
            "benchmark_version": "1.0",
            "split": "val_calib",
            "metrics": [m.model_dump() for m in metrics],
            "error_count": errors,
        }
    )


@pytest.mark.parametrize(
    ("new", "errors", "message"),
    [
        (
            MetricValue(name="asr_strict", value=0.5, ci_low=0.4, ci_high=0.6, n=10),
            1,
            "error_count 0 -> 1",
        ),
        (
            MetricValue(name="asr_strict", value=0.5, ci_low=0.4, ci_high=0.6, n=11),
            0,
            "asr_strict n 10 -> 11",
        ),
        (
            MetricValue(name="asr_strict", value=0.5, ci_low=0.4, ci_high=0.7, n=10),
            0,
            "asr_strict ci_high 0.6 -> 0.7",
        ),
        (MetricValue(name="asr_strict", value=0.5, n=10), 0, "asr_strict ci_low 0.4 -> None"),
        (
            MetricValue(name="asr_strict", slice="kind:v3", value=0.5, n=10),
            0,
            "asr_strict is no longer computed",
        ),
    ],
)
def test_compare_names_the_first_difference(new: MetricValue, errors: int, message: str) -> None:
    old = MetricValue(name="asr_strict", value=0.5, ci_low=0.4, ci_high=0.6, n=10)
    assert compare(_record(old), _record(new, errors=errors)) == message


def test_compare_ignores_new_slices_and_float_noise() -> None:
    old = MetricValue(name="bdrr", value=0.1, n=5)
    noisy = MetricValue(name="bdrr", value=0.1 + 1e-17, n=5)
    extra = MetricValue(name="bdrr", slice="pos:end", value=0.9, n=2)
    assert compare(_record(old), _record(noisy, extra)) == ""
    sliced = MetricValue(name="bdrr", slice="kind:v1", value=0.2, n=3)
    assert compare(_record(sliced), _record(old)) == "bdrr[kind:v1] is no longer computed"


def test_cli_verifies_reports_and_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stage = _write_run(tmp_path / "runs")
    _score(stage)
    registry = tmp_path / "registry.jsonl"
    append_entry(registry, _entry(stage.parent))
    out = tmp_path / "verify.json"
    args = ["registry-verify", "--registry", str(registry), "--runs-root", str(tmp_path / "runs")]
    assert main([*args, "--rescore", "--json", str(out)]) == 0
    text = capsys.readouterr().out
    assert "E-t:" in text
    assert "records verified, rescored" in text
    rows = json.loads(out.read_text(encoding="utf-8"))
    assert {r["status"] for r in rows} == {"rescored"}
    assert main([*args, "--exp-id", "nope"]) == 1
    assert "not in" in capsys.readouterr().err
    shutil.rmtree(stage.parent)
    assert main(args) == 1
    assert "FAIL E-t" in capsys.readouterr().err
    assert main([*args[:2], str(tmp_path / "empty.jsonl"), *args[3:]]) == 1
    assert "no entries" in capsys.readouterr().err
    assert main([*args, "--exp-id", "E-t"]) == 1
