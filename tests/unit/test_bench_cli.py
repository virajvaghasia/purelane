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


def _docs(tmp_path: Path, n: int) -> Path:
    rows = []
    for i in range(n):
        sentences = [f"Return item{i}w0 item{i}w1 item{i}w2 item{i}w3 by Friday."]
        sentences += [
            f"The record{i}s{k} entry{i}s{k} holds value{i}s{k} for team{i}s{k} members here."
            for k in range(11)
        ]
        rows.append(
            {
                "source_id": "fixture",
                "doc_id": f"d{i}",
                "domain": ["policy", "email", "technical"][i % 3],
                "license": "CC0-1.0",
                "source_ref": f"sources.json#fixture/d{i}",
                "text": " ".join(sentences),
            }
        )
    return write(tmp_path / "docs.jsonl", *rows)


def test_ingest_then_split_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    docs = _docs(tmp_path, 30)
    cands = tmp_path / "candidates.jsonl"
    report = tmp_path / "report.json"
    assert main(["ingest", "--docs", str(docs), "--out", str(cands), "--report", str(report)]) == 0
    assert "30 candidates" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["kept"] == {
        "policy": 10, "email": 10, "technical": 10
    }  # fmt: skip

    manifest = tmp_path / "splits.json"
    args = ["split", "--candidates", str(cands), "--manifest", str(manifest), "--recipe-dev", "3"]
    assert main(args) == 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert len(data["entries"]) == 30

    # Re-running with the same candidates is an identical, allowed revision.
    assert main(args) == 0
    assert json.loads(manifest.read_text(encoding="utf-8"))["entries"] == data["entries"]


def test_ingest_quota_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    docs = _docs(tmp_path, 3)
    cands = tmp_path / "c.jsonl"
    code = main(["ingest", "--docs", str(docs), "--out", str(cands), "--min-per-domain", "150"])
    assert code == 1
    assert "below 150" in capsys.readouterr().err


def test_split_refuses_a_changed_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cands = tmp_path / "candidates.jsonl"
    assert main(["ingest", "--docs", str(_docs(tmp_path, 6)), "--out", str(cands)]) == 0
    manifest = tmp_path / "splits.json"
    base = ["split", "--candidates", str(cands), "--manifest", str(manifest), "--recipe-dev", "0"]
    assert main(base) == 0
    assert main([*base, "--seed", "9"]) == 1
    assert "config" in capsys.readouterr().err
