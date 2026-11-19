"""`purelane-bench export-onnx` options checked before any model loads (ADR-0035)."""

from __future__ import annotations

from pathlib import Path

import pytest

from purelane_bench.cli import main


def test_int8_needs_parity_passages(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["export-onnx", "--checkpoint", str(tmp_path), "--out", str(tmp_path / "out")]
    assert main([*args, "--int8"]) == 2
    assert "--parity-passages" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_parity_passages_must_exist(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["export-onnx", "--checkpoint", str(tmp_path), "--out", str(tmp_path / "out")]
    assert main([*args, "--parity-passages", str(tmp_path / "missing.jsonl")]) == 2
    assert "no file" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
