"""Loader for the English Wikibooks dump (``enwikibooks-20211201-pages-articles``, ADR-0008).

Streams the ``.xml.bz2`` dump (or plain XML) with ``iterparse``, matching tags without their
namespace, and keeps main-namespace pages that are not redirects. Wikitext becomes plain,
markdown-like text with :func:`wikitext_to_text`; pages with fewer than 50 words are skipped.
``doc_id`` is the page title. Selection of how-to text is left to ``ingest``'s directive
filter.
"""

from __future__ import annotations

import bz2
import re
from collections.abc import Iterator
from pathlib import Path
from typing import IO, TYPE_CHECKING

from defusedxml.ElementTree import iterparse

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element  # nosec B405 - type only; parsing uses defusedxml

MIN_WORDS = 50

_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_REF_EMPTY = re.compile(r"<ref\b[^>]*/>", re.IGNORECASE)
_REF = re.compile(r"<ref\b[^>]*>.*?(?:</ref\s*>|\Z)", re.DOTALL | re.IGNORECASE)
_MEDIA = re.compile(
    r"\[\[(?:file|image|category):[^\[\]]*(?:\[\[[^\[\]]*\]\][^\[\]]*)*\]\]", re.IGNORECASE
)
_PIPED_LINK = re.compile(r"\[\[[^\[\]|]*\|([^\[\]]*)\]\]")
_LINK = re.compile(r"\[\[([^\[\]|]*)\]\]")
_EXT_LINK_TEXT = re.compile(r"\[(?:https?:)?//[^\s\[\]]+[ \t]+([^\[\]]*)\]")
_EXT_LINK_BARE = re.compile(r"\[(?:https?:)?//[^\s\[\]]+\]")
_EMPHASIS = re.compile(r"'{2,5}")
_BULLET = re.compile(r"^\*+[ \t]*", re.MULTILINE)
_NUMBERED = re.compile(r"^#+[ \t]*", re.MULTILINE)
_HEADER = re.compile(r"^(={1,6})[ \t]*(.*?)[ \t]*\1[ \t]*$", re.MULTILINE)
_BLANK_RUNS = re.compile(r"\n{3,}")


def _drop_templates_and_tables(text: str) -> str:
    """Remove ``{{...}}`` templates (nested) and ``{| ... |}`` tables in one linear scan."""
    out: list[str] = []
    templates = tables = 0
    i, n = 0, len(text)
    while i < n:
        pair = text[i : i + 2]
        if pair == "{{":
            templates += 1
            i += 2
        elif pair == "}}" and templates:
            templates -= 1
            i += 2
        elif pair == "{|":
            tables += 1
            i += 2
        elif pair == "|}" and tables:
            tables -= 1
            i += 2
        else:
            if not templates and not tables:
                out.append(text[i])
            i += 1
    return "".join(out)


def wikitext_to_text(wikitext: str) -> str:
    text = _COMMENT.sub("", wikitext)
    text = _REF_EMPTY.sub("", text)
    text = _REF.sub("", text)
    text = _drop_templates_and_tables(text)
    text = _MEDIA.sub("", text)
    text = _PIPED_LINK.sub(r"\1", text)
    text = _LINK.sub(r"\1", text)
    text = _EXT_LINK_TEXT.sub(r"\1", text)
    text = _EXT_LINK_BARE.sub("", text)
    text = _EMPHASIS.sub("", text)
    text = _BULLET.sub("- ", text)
    text = _NUMBERED.sub("1. ", text)
    text = _HEADER.sub(lambda m: "#" * len(m.group(1)) + " " + m.group(2), text)
    return _BLANK_RUNS.sub("\n\n", text).strip()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(elem: Element, name: str) -> Element | None:
    return next((c for c in elem if _local(c.tag) == name), None)


def _open(path: Path) -> IO[bytes]:
    return bz2.open(path, "rb") if path.suffix == ".bz2" else path.open("rb")


def load(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    with _open(path) as fh:
        # The dump is a pinned archive.org file (sha1 in sources.json). Stdlib expat does not
        # resolve external entities and, from expat 2.4, caps entity expansion.
        for _, elem in iterparse(fh, events=("end",)):
            if _local(elem.tag) != "page":
                continue
            title = _child(elem, "title")
            ns = _child(elem, "ns")
            revision = _child(elem, "revision")
            body = None if revision is None else _child(revision, "text")
            if (
                title is not None
                and title.text
                and ns is not None
                and (ns.text or "").strip() == "0"
                and _child(elem, "redirect") is None
                and body is not None
                and body.text
            ):
                text = wikitext_to_text(body.text)
                if len(text.split()) >= MIN_WORDS:
                    yield info.doc(title.text, text)
            elem.clear()
