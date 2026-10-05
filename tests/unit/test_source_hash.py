"""Content hashes for downloaded sources (PLAN §4.1 manifest; NFR5 identical rebuilds)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from source_hash import record_download, source_sha256


def test_single_file_hash_is_its_sha256(tmp_path: Path) -> None:
    f = tmp_path / "a.tar.gz"
    f.write_bytes(b"abc")
    assert source_sha256(f) == hashlib.sha256(b"abc").hexdigest()


def test_directory_hash_covers_paths_and_contents_but_not_hidden_dirs(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "x.md").write_text("one", encoding="utf-8")
    (tmp_path / "y.md").write_text("two", encoding="utf-8")
    base = source_sha256(tmp_path)
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref", encoding="utf-8")
    (tmp_path / ".cache" / "huggingface").mkdir(parents=True)
    (tmp_path / ".cache" / "huggingface" / "meta").write_text("timestamp", encoding="utf-8")
    assert source_sha256(tmp_path) == base
    (tmp_path / "y.md").write_text("changed", encoding="utf-8")
    assert source_sha256(tmp_path) != base
    (tmp_path / "y.md").write_text("two", encoding="utf-8")
    (tmp_path / "y.md").rename(tmp_path / "z.md")
    assert source_sha256(tmp_path) != base


def test_record_download_updates_one_manifest_entry(tmp_path: Path) -> None:
    manifest = tmp_path / "sources.json"
    entries = [{"source_id": "a", "sha256": None, "download_date": None}, {"source_id": "b"}]
    manifest.write_text(json.dumps({"manifest_version": 1, "sources": entries}), encoding="utf-8")
    f = tmp_path / "a.bin"
    f.write_bytes(b"x")
    record_download(manifest, "a", f, date="2026-10-05")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["sources"][0] == {
        "source_id": "a",
        "sha256": hashlib.sha256(b"x").hexdigest(),
        "download_date": "2026-10-05",
    }
    assert data["sources"][1] == {"source_id": "b"}
    assert manifest.read_text(encoding="utf-8").endswith("}\n")
    with pytest.raises(KeyError, match="zzz"):
        record_download(manifest, "zzz", f, date="2026-10-05")
