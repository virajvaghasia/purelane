"""Loader for the Python 3.10.1 plain-text documentation (``python-3.10.1-docs-text``, PSF-2.0).

Accepts the ``.tar.bz2`` archive (streamed, never extracted) or an extracted directory. Only
the ``library/``, ``howto/``, ``tutorial/``, ``using/`` and ``faq/`` sections are kept;
``whatsnew/``, ``c-api/`` and the license and copyright pages are skipped. ``doc_id`` is the
path inside the docs root, e.g. ``library/os.txt``.
"""

from __future__ import annotations

import tarfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

KEEP_SECTIONS = frozenset({"library", "howto", "tutorial", "using", "faq"})


def _doc_path(raw: str) -> str | None:
    """Path inside the docs root, or None when the file is not kept."""
    parts = PurePosixPath(raw).parts
    if parts and parts[0].startswith("python-") and parts[0].endswith("-docs-text"):
        parts = parts[1:]
    if len(parts) < 2 or parts[0] not in KEEP_SECTIONS or not parts[-1].endswith(".txt"):
        return None
    return "/".join(parts)


def load(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    if path.is_dir():
        for file in sorted(path.rglob("*.txt")):
            doc_id = _doc_path(file.relative_to(path).as_posix())
            if doc_id is not None:
                yield info.doc(doc_id, file.read_text(encoding="utf-8", errors="replace"))
        return
    with tarfile.open(path, mode="r|*") as archive:
        for member in archive:
            doc_id = _doc_path(member.name)
            if doc_id is None or not member.isfile():
                continue
            handle = archive.extractfile(member)
            if handle is None:  # pragma: no cover - regular files always have data
                continue
            yield info.doc(doc_id, handle.read().decode("utf-8", errors="replace"))
