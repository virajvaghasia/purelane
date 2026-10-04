"""Stack Exchange data dump, 2021-12-06 (ADR-0008).

Reads one ``Posts.xml`` or a directory holding one ``Posts.xml`` per site (the site is the
file's parent directory name). Rows are streamed with ``iterparse`` and cleared as they go.
Questions and answers with a score of at least 1 are kept; bodies are HTML. Each post carries
the CC BY-SA version in force on its creation date.

XML is parsed with ``defusedxml``, which refuses entity expansion and external references,
even though the input is the pinned, checksummed dump from ``sources.json``.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from defusedxml.ElementTree import iterparse

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

POST_TYPES = frozenset({"1", "2"})  # question, answer
MIN_SCORE = 1


def license_for(creation_date: str) -> str:
    """CC BY-SA version by contribution date (Stack Exchange licensing help)."""
    day = creation_date[:10]
    if day < "2011-04-08":
        return "CC-BY-SA-2.5"
    if day <= "2018-05-02":
        return "CC-BY-SA-3.0"
    return "CC-BY-SA-4.0"


def _files(path: Path) -> list[Path]:
    return sorted(path.rglob("Posts.xml")) if path.is_dir() else [path]


def load(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    for file in _files(path):
        site = file.parent.name
        events = iterparse(file, events=("end",))
        for _, elem in events:
            if elem.tag == "row":
                attrs = dict(elem.attrib)
                body = attrs.get("Body", "")
                if (
                    attrs.get("PostTypeId") in POST_TYPES
                    and int(attrs.get("Score", "0")) >= MIN_SCORE
                    and body.strip()
                ):
                    stamped = info.model_copy(
                        update={"license": license_for(attrs.get("CreationDate", ""))}
                    )
                    yield stamped.doc(f"{site}/{attrs['Id']}", body, html=True)
            elem.clear()
