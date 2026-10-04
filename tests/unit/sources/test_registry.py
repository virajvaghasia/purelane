"""Every source in the committed manifest has a loader, and the CLI runs one end to end."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from purelane_bench.cli import main
from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources.registry import LOADERS, source_info
from purelane_bench.schema import Domain, read_jsonl

MANIFEST = Path(__file__).parents[3] / "data" / "manifests" / "sources.json"


def test_every_manifest_source_has_a_loader() -> None:
    ids = {s["source_id"] for s in json.loads(MANIFEST.read_text(encoding="utf-8"))["sources"]}
    assert ids == set(LOADERS)


def test_source_info_reads_the_manifest() -> None:
    info = source_info(MANIFEST, "python_docs")
    assert info.domain is Domain.TECHNICAL
    with pytest.raises(KeyError, match="nope"):
        source_info(MANIFEST, "nope")


def test_load_source_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = tmp_path / "handbook"
    repo.mkdir()
    words = " ".join(f"word{i}" for i in range(60))
    (repo / "travel.md").write_text(
        f"---\ntitle: Travel\n---\n# Travel\n\nBook trains early. {words}\n", encoding="utf-8"
    )
    out = tmp_path / "docs.jsonl"
    code = main(
        [
            "load-source",
            "gsa_tts_handbook",
            str(repo),
            "--manifest",
            str(MANIFEST),
            "--out",
            str(out),
        ]
    )
    assert code == 0
    (doc,) = read_jsonl(out, SourceDoc)
    assert doc.source_id == "gsa_tts_handbook"
    assert doc.domain is Domain.POLICY
    assert "1 documents" in capsys.readouterr().out
