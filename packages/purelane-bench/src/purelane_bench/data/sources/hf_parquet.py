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


LEXGLUE_BLOCK = 200


def load_lexglue_unfair_tos(
    path: Path, info: SourceInfo, *, block: int = LEXGLUE_BLOCK
) -> Iterator[SourceDoc]:
    """Consecutive sentences joined into blocks of ``block`` (one document each).

    Rows are single ToS sentences in document order, without document ids, so a block of
    consecutive rows within one LexGLUE split stands in for a source document: the chunker
    cuts it into passages, and all passages of a block share a cluster and a split. A ToS
    document that straddles a block boundary can still be split across two blocks.
    ``path`` is the snapshot root (with ``unfair_tos/``) or that config directory.
    """
    config = path / "unfair_tos"
    for file in _files(config if config.is_dir() else path, "*.parquet"):
        split = file.name.split("-", 1)[0]
        texts = [str(row["text"]).strip() for row in _rows(file, ["text"])]
        for k in range(0, len(texts), block):
            yield info.doc(f"{split}/{k // block}", " ".join(texts[k : k + block]))


def load_github_readmes(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    columns = ["content", "repo_name", "path", "license"]
    for file in _files(path, "data/*.parquet"):
        for row in _rows(file, columns):
            name = str(row["path"]).rsplit("/", 1)[-1]
            license_id = str(row["license"])
            if name.lower() != "readme.md" or license_id not in README_LICENSES:
                continue
            per_repo = info.model_copy(update={"license": license_id})
            yield per_repo.doc(f"{row['repo_name']}/{row['path']}", str(row["content"]))


def load_natural_questions(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    seen: set[str] = set()
    # The snapshot keeps train under default/ and validation under dev/.
    for file in _files(path, "default/*.parquet") + _files(path, "dev/*.parquet"):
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
