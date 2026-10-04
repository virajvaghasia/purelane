"""Loader for a checked-out markdown handbook repository (ADR-0008).

Used for the GSA TTS Handbook (``GSA-TTS/handbook@8b508acd``) and the GitLab handbook
(``gitlab-com/content-sites/handbook@e3b4a7e``). Every ``*.md`` file outside hidden
directories is read in sorted order; YAML front matter, Hugo/Jekyll shortcodes, Liquid tags
and ``<script>``/``<style>`` blocks are removed, and the rest of the markdown is kept. Files
with fewer than 50 words left are skipped. ``doc_id`` is the path relative to the repo root.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

MIN_WORDS = 50

_FRONT_MATTER = re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)", re.DOTALL)
_SCRIPT_STYLE = re.compile(r"<(script|style)\b[^>]*>.*?(?:</\1\s*>|\Z)", re.DOTALL | re.IGNORECASE)
_SHORTCODE = re.compile(r"\{\{[<%][^{}]*[>%]\}\}")
_LIQUID_TAG = re.compile(r"\{%[^%]*%\}")
_EXPRESSION = re.compile(r"\{\{[^{}]*\}\}")


def clean_markdown(text: str) -> str:
    """Markdown without front matter, template tags, scripts or styles."""
    text = text.replace("\r\n", "\n")
    text = _FRONT_MATTER.sub("", text, count=1)
    text = _SCRIPT_STYLE.sub("", text)
    for pattern in (_SHORTCODE, _LIQUID_TAG, _EXPRESSION):
        text = pattern.sub("", text)
    return text.strip()


def load(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    for file in sorted(path.rglob("*.md")):
        rel = file.relative_to(path)
        if any(part.startswith(".") for part in rel.parts):
            continue
        text = clean_markdown(file.read_text(encoding="utf-8", errors="replace"))
        if len(text.split()) < MIN_WORDS:
            continue
        yield info.doc(rel.as_posix(), text)
