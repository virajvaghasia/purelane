"""Text extraction and cleaning (PLAN §4.2 step 1).

Markdown structure and HTML comments are kept, because legitimate directives and planted ones
both live there. Zero-width and tag characters are never removed: originals keep whatever they
contain, and the screen (``screen.py``) decides about them.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

_BLANK_RUNS = re.compile(r"\n{3,}")
_INLINE_SPACE = re.compile(r"[ \t\r\n\f\v]+")
_BLOCK_TAGS = frozenset(
    [
        "address",
        "article",
        "aside",
        "blockquote",
        "dd",
        "div",
        "dl",
        "dt",
        "figure",
        "footer",
        "form",
        "header",
        "hr",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tbody",
        "thead",
        "tfoot",
        "tr",
        "ul",
    ]
)
_SKIP_TAGS = frozenset({"script", "style", "noscript", "template", "head", "title"})
_HEADERS = {f"h{i}": i for i in range(1, 7)}


def clean_text(text: str) -> str:
    """Normalize newlines, drop a leading BOM, trailing spaces and runs of blank lines."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip(" \t") for line in text.split("\n")]
    return _BLANK_RUNS.sub("\n\n", "\n".join(lines)).strip("\n \t")


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _HEADERS:
            self.parts.append("\n\n" + "#" * _HEADERS[tag] + " ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag == "br":
            self.parts.append("\n")
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _HEADERS or tag in _BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(_INLINE_SPACE.sub(" ", data))

    def handle_comment(self, data: str) -> None:
        if not self._skip:
            self.parts.append(f"\n\n<!--{data}-->\n\n")


def html_to_text(html: str) -> str:
    """Markdown-like text from HTML: headers, list items, paragraphs and comments survive."""
    parser = _Extractor()
    parser.feed(html)
    parser.close()
    lines = [line.strip(" ") for line in "".join(parser.parts).split("\n")]
    return clean_text("\n".join(lines))
