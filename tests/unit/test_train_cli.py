"""`purelane-bench train` options that are checked before any model loads."""

from __future__ import annotations

from pathlib import Path

import pytest

from purelane_bench.cli import main


def test_mask_values_needs_the_old_recipe(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["train", "--groups", str(tmp_path / "g"), "--variants", str(tmp_path / "v")]
    args += ["--out", str(tmp_path / "out"), "--mask-values"]
    assert main(args) == 2  # value swap is the default since ADR-0019's outcome
    assert "--no-value-swap" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
