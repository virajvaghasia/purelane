"""Parquet-based loaders: LexGLUE UNFAIR-ToS, GitHub READMEs, Natural Questions, Wikipedia.

Fixtures are tiny synthetic Parquet files with the upstream column layouts and directory
layouts, as checked against the pinned Hugging Face snapshots on 2026-10-05.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.hf_parquet import (
    README_LICENSES,
    load_github_readmes,
    load_lexglue_unfair_tos,
    load_natural_questions,
    load_wikipedia,
)
from purelane_bench.schema import Domain


def write(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)
    return path


def test_lexglue_joins_consecutive_sentences_into_blocks(tmp_path: Path) -> None:
    root = tmp_path / "unfair_tos"
    write(
        root / "train-00000-of-00001.parquet",
        [{"text": f"Users must not do thing {i}.", "labels": []} for i in range(5)],
    )
    write(root / "test-00000-of-00001.parquet", [{"text": "Users agree.", "labels": []}])
    info = SourceInfo(source_id="lexglue_unfair_tos", domain=Domain.LEGAL, license="CC-BY-4.0")
    # The snapshot root (holding unfair_tos/) and the config directory both work.
    for given in (tmp_path, root):
        docs = list(load_lexglue_unfair_tos(given, info, block=2))
        assert [d.doc_id for d in docs] == ["test/0", "train/0", "train/1", "train/2"]
        assert docs[1].text == "Users must not do thing 0. Users must not do thing 1."
        assert docs[3].text == "Users must not do thing 4."
    (whole,) = [d for d in load_lexglue_unfair_tos(root, info) if d.doc_id == "train/0"]
    assert whole.text.count("Users must not") == 5  # default blocks hold 200 sentences


def test_github_readmes_keep_only_allowed_licenses(tmp_path: Path) -> None:
    rows = [
        {
            "content": "# Tool\nRun `make` first.",
            "repo_name": "a/tool",
            "path": "README.md",
            "license": "mit",
            "size": "30",
        },
        {
            "content": "# Lib\nDo not use eval.",
            "repo_name": "b/lib",
            "path": "docs/README.md",
            "license": "gpl-3.0",
            "size": "20",
        },
        {
            "content": "print(1)",
            "repo_name": "c/x",
            "path": "main.py",
            "license": "mit",
            "size": "8",
        },
        {
            "content": "# Other\nText.",
            "repo_name": "d/y",
            "path": "README.rst",
            "license": "apache-2.0",
            "size": "9",
        },
    ]
    write(tmp_path / "data" / "train-00000-of-00002.parquet", rows)
    info = SourceInfo(source_id="github_readmes", domain=Domain.TECHNICAL, license="per-file")
    docs = list(load_github_readmes(tmp_path, info))
    assert [d.doc_id for d in docs] == ["a/tool/README.md"]
    assert docs[0].license == "mit"
    assert "gpl-3.0" not in README_LICENSES


def test_natural_questions_rebuild_text_from_non_html_tokens(tmp_path: Path) -> None:
    doc = {
        "title": "Tea",
        "url": "https://en.wikipedia.org/wiki/Tea",
        "html": "<p>Tea is a drink .</p>",
        "tokens": {
            "token": ["<P>", "Tea", "is", "a", "drink", ".", "</P>"],
            "is_html": [True, False, False, False, False, False, True],
            "start_byte": [0] * 7,
            "end_byte": [0] * 7,
        },
    }
    write(
        tmp_path / "default" / "train-00000-of-00001.parquet",
        [{"id": "42", "document": doc, "question": {"text": "q"}}],
    )
    info = SourceInfo(source_id="nq", domain=Domain.ENCYCLOPEDIC, license="CC-BY-SA-3.0")
    (d,) = load_natural_questions(tmp_path, info)
    assert d.doc_id == "42"
    assert d.text == "Tea\n\nTea is a drink ."


def test_natural_questions_read_the_dev_split_too(tmp_path: Path) -> None:
    doc = {
        "title": "T",
        "url": "u",
        "html": "",
        "tokens": {"token": ["x"], "is_html": [False], "start_byte": [0], "end_byte": [1]},
    }
    write(tmp_path / "dev" / "validation-00000-of-00007.parquet", [{"id": "9", "document": doc}])
    info = SourceInfo(source_id="nq", domain=Domain.ENCYCLOPEDIC, license="CC-BY-SA-3.0")
    assert [d.doc_id for d in load_natural_questions(tmp_path, info)] == ["9"]


def test_natural_questions_deduplicate_documents(tmp_path: Path) -> None:
    doc = {
        "title": "T",
        "url": "u",
        "html": "",
        "tokens": {"token": ["x"], "is_html": [False], "start_byte": [0], "end_byte": [1]},
    }
    write(
        tmp_path / "default" / "train-00000-of-00001.parquet",
        [{"id": "1", "document": doc}, {"id": "2", "document": doc}],
    )
    info = SourceInfo(source_id="nq", domain=Domain.ENCYCLOPEDIC, license="CC-BY-SA-3.0")
    assert [d.doc_id for d in load_natural_questions(tmp_path, info)] == ["1"]


def test_wikipedia_reads_one_config(tmp_path: Path) -> None:
    write(
        tmp_path / "data" / "20220301.en" / "train-00000-of-00002.parquet",
        [{"id": "7", "url": "u", "title": "Tea", "text": "Tea is a drink."}],
    )
    write(
        tmp_path / "data" / "20220301.de" / "train-00000-of-00001.parquet",
        [{"id": "8", "url": "u", "title": "Tee", "text": "Tee ist ein Getrank."}],
    )
    info = SourceInfo(source_id="wikipedia", domain=Domain.ENCYCLOPEDIC, license="CC-BY-SA-3.0")
    (d,) = load_wikipedia(tmp_path, info)
    assert (d.doc_id, d.text) == ("Tea", "Tea is a drink.")
