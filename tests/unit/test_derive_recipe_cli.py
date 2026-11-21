"""derive-recipe: the same checkpoint read with an extended canonical recipe (ADR-0036)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from purelane_bench.cli import main


def _checkpoint(tmp_path: Path, canonical: str | None = "canon-v2+swap") -> Path:
    ckpt = tmp_path / "ckpt"
    ckpt.mkdir()
    config = {"k": 2, "features": [], "canonical": canonical}
    (ckpt / "detector.json").write_text(json.dumps(config), encoding="utf-8")
    (ckpt / "model.safetensors").write_bytes(b"weights")
    (ckpt / "eval_val_tune").mkdir()
    return ckpt


def _run(ckpt: Path, out: Path, recipe: str = "canon-v2+swap+split") -> int:
    return main(["derive-recipe", "--checkpoint", str(ckpt), "--recipe", recipe, "--out", str(out)])


def test_derived_checkpoint_links_the_weights_and_records_its_source(tmp_path: Path) -> None:
    ckpt = _checkpoint(tmp_path)
    out = tmp_path / "split"
    assert _run(ckpt, out) == 0
    assert (out / "model.safetensors").is_symlink()
    assert (out / "model.safetensors").read_bytes() == b"weights"
    assert not (out / "eval_val_tune").exists()  # results of the source stay with it
    config = json.loads((out / "detector.json").read_text(encoding="utf-8"))
    assert config["canonical"] == "canon-v2+swap+split"
    assert config["k"] == 2
    source = (ckpt / "detector.json").read_bytes()
    assert config["derived_from"] == {
        "checkpoint": str(ckpt.resolve()),
        "detector_json_sha256": hashlib.sha256(source).hexdigest(),
        "canonical": "canon-v2+swap",
    }
    assert json.loads(source)["canonical"] == "canon-v2+swap"  # the source is untouched


def test_refuses_an_unknown_recipe(tmp_path: Path) -> None:
    assert _run(_checkpoint(tmp_path), tmp_path / "out", "canon-v9") == 2
    assert not (tmp_path / "out").exists()


def test_refuses_a_recipe_that_does_not_extend_the_checkpoints(tmp_path: Path) -> None:
    ckpt = _checkpoint(tmp_path, canonical="canon-v2+values")
    assert _run(ckpt, tmp_path / "out") == 2
    assert not (tmp_path / "out").exists()


def test_refuses_a_checkpoint_without_a_recipe(tmp_path: Path) -> None:
    assert _run(_checkpoint(tmp_path, canonical=None), tmp_path / "out") == 2


def test_refuses_to_overwrite(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    assert _run(_checkpoint(tmp_path), out) == 2
