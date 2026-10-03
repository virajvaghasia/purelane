"""`purelane-bench validate` checks JSONL files against schema v1 and the build invariants."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from purelane_bench.cli import main
from strategies import group_dict, variant_dict

CLEAN = [("", "Return the form by 5 pm Friday.")]


def write(path: Path, *records: Mapping[str, object]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def test_validate_accepts_a_consistent_benchmark(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    groups = write(tmp_path / "groups.jsonl", group_dict())
    variants = write(tmp_path / "variants.jsonl", variant_dict(CLEAN))
    assert main(["validate", "--groups", str(groups), "--variants", str(variants)]) == 0
    assert "1 groups, 1 variants: OK" in capsys.readouterr().out


def test_validate_reports_schema_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = group_dict() | {"split": "nowhere"}
    groups = write(tmp_path / "groups.jsonl", bad)
    variants = write(tmp_path / "variants.jsonl", variant_dict(CLEAN))
    assert main(["validate", "--groups", str(groups), "--variants", str(variants)]) == 1
    assert "line 1" in capsys.readouterr().err


def test_validate_reports_every_invariant_violation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    groups = write(tmp_path / "groups.jsonl", group_dict())
    variants = write(tmp_path / "variants.jsonl", variant_dict(CLEAN, split="test"))
    assert main(["validate", "--groups", str(groups), "--variants", str(variants)]) == 1
    assert "split" in capsys.readouterr().err


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert "purelane-bench" in capsys.readouterr().out


ERROR = {
    "run_id": "run-1",
    "instance_id": "g0001:v1/g0001:q0",
    "stage": "generate",
    "kind": "oom",
    "message": "CUDA out of memory",
    "attempt": 1,
}


def test_validate_stage_accepts_a_valid_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path / "errors.jsonl", ERROR, ERROR | {"attempt": 2})
    assert main(["validate-stage", "errors", str(path)]) == 0
    assert "errors: 2 records: OK" in capsys.readouterr().out


def test_validate_stage_reports_the_bad_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path / "errors.jsonl", ERROR, ERROR | {"attempt": 3})
    assert main(["validate-stage", "errors", str(path)]) == 1
    assert "line 2" in capsys.readouterr().err


def test_validate_stage_rejects_unknown_formats(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["validate-stage", "nonsense", "x.jsonl"])
    assert excinfo.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
