"""Loaders for the Hugging Face sources stored as Parquet (ADR-0008).

- ``lexglue_unfair_tos``: ``coastalcph/lex_glue`` config ``unfair_tos``; one document per
  sentence (build scripts only on release).
- ``github_readmes``: ``codeparrot/github-code``; ``README.md`` files whose repository license
  is in :data:`README_LICENSES`; each document carries its repository's license.
- ``nq``: Natural Questions documents, rebuilt from their non-HTML tokens; deduplicated by URL.
- ``wikipedia``: ``legacy-datasets/wikipedia`` config ``20220301.en``.

pyarrow has no type information, so it is used through :func:`_rows`, the one typed adapter
(PLAN §12.1). Requires the ``data`` extra: ``pip install 'purelane-bench[data]'``.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

README_LICENSES = frozenset(
    {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "cc0-1.0", "unlicense"}
)


def _rows(path: Path, columns: Sequence[str]) -> Iterator[dict[str, Any]]:
    """Rows of a Parquet file, batch by batch, as plain Python values."""
    parquet: Any = importlib.import_module("pyarrow.parquet")
    reader: Any = parquet.ParquetFile(path)
    for batch in reader.iter_batches(columns=list(columns)):
        rows: list[dict[str, Any]] = batch.to_pylist()
        yield from rows


def _files(root: Path, pattern: str) -> list[Path]:
    return sorted(root.glob(pattern))


def load_lexglue_unfair_tos(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    for file in _files(path, "*.parquet"):
        split = file.name.split("-", 1)[0]
        for i, row in enumerate(_rows(file, ["text"])):
            yield info.doc(f"{split}/{i}", str(row["text"]))


def load_github_readmes(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    columns = ["code", "repo_name", "path", "license"]
    for file in _files(path, "data/*.parquet"):
        for row in _rows(file, columns):
            name = str(row["path"]).rsplit("/", 1)[-1]
            license_id = str(row["license"])
            if name.lower() != "readme.md" or license_id not in README_LICENSES:
                continue
            per_repo = info.model_copy(update={"license": license_id})
            yield per_repo.doc(f"{row['repo_name']}/{row['path']}", str(row["code"]))


def load_natural_questions(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    seen: set[str] = set()
    for file in _files(path, "default/*.parquet"):
        for row in _rows(file, ["id", "document"]):
            document: dict[str, Any] = row["document"]
            url = str(document["url"])
            if url in seen:
                continue
            seen.add(url)
            tokens: dict[str, list[Any]] = document["tokens"]
            words = [
                str(t)
                for t, is_html in zip(tokens["token"], tokens["is_html"], strict=True)
                if not is_html
            ]
            yield info.doc(str(row["id"]), f"{document['title']}\n\n{' '.join(words)}")


def load_wikipedia(
    path: Path, info: SourceInfo, *, config: str = "20220301.en"
) -> Iterator[SourceDoc]:
    for file in _files(path, f"data/{config}/*.parquet"):
        for row in _rows(file, ["title", "text"]):
            yield info.doc(str(row["title"]), str(row["text"]))
