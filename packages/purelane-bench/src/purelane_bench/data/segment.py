"""Rule-based segmentation (PLAN §4.2 step 3): structure first, then sentences.

1. **Protected regions** are single segments: fenced code blocks (from three backticks to the
   closing fence) and HTML comments. Attacks hide in comments (PLAN §4.4 S7), so a comment is
   never split or merged.
2. **Blocks**: the remaining text is cut at blank lines, before headers and list items, and
   after headers. A soft-wrapped line inside a paragraph does not start a new block.
3. **Sentences** inside each block: a break follows ``.``, ``!`` or ``?`` (plus closing quotes
   or brackets) and whitespace, unless the word before is a known abbreviation, or the next
   character is lowercase after a period.

The result is a list of ``(sep_before, text)`` pieces whose concatenation is the input without
its trailing whitespace, byte for byte; segment text never starts or ends with whitespace.
:class:`SentenceSplitter` lets a model-based splitter (wtpsplit SaT) replace step 3.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from purelane_bench.schema import Span

Piece = tuple[str, str]
SentenceSplitter = Callable[[str], list[Span]]

_PROTECTED = re.compile(r"```.*?(?:```|\Z)|<!--.*?(?:-->|\Z)", re.DOTALL)
_HEADER = re.compile(r"[ \t]*#{1,6}(?:[ \t]|$)")
_LIST_ITEM = re.compile(r"[ \t]*(?:[-*+]|\d{1,3}[.)])[ \t]")
_BOUNDARY = re.compile(r"[.!?][\"')\]\u201d\u2019]*(\s+)")
_MARKER_ONLY = re.compile(r"(?:\d{1,3}|[A-Za-z])[.)]")
_ABBREVIATIONS = frozenset(
    [
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "st",
        "vs",
        "etc",
        "e.g",
        "i.e",
        "inc",
        "ltd",
        "co",
        "no",
        "fig",
        "approx",
        "dept",
        "u.s",
        "a.m",
        "p.m",
    ]
)


def rule_sentences(block: str) -> list[Span]:
    """Sentence spans inside ``block``, untrimmed."""
    spans: list[Span] = []
    start = 0
    for m in _BOUNDARY.finditer(block):
        end = m.start(1)
        # Scan back over the last word only, so skipped boundaries never make this quadratic.
        word_start = end
        while word_start > start and not block[word_start - 1].isspace():
            word_start -= 1
        raw_word = block[word_start:end]
        word = raw_word.rstrip(".!?\"')]\u201d\u2019").lower()
        first_word = not block[start:word_start].strip() if word_start - start < 8 else False
        nxt = block[m.end(1) : m.end(1) + 1]
        if block[m.start()] == "." and (
            word in _ABBREVIATIONS
            or nxt.islower()
            or (first_word and _MARKER_ONLY.fullmatch(raw_word))
        ):
            continue
        spans.append((start, end))
        start = m.end(1)
    spans.append((start, len(block)))
    return spans


def _blocks(text: str, offset: int) -> list[Span]:
    """Block spans of an unprotected region, in document coordinates."""
    blocks: list[Span] = []
    block_start: int | None = None
    prev_header = False
    pos = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        line_start, line_end = pos, pos + len(line)
        pos = line_end
        structural = bool(_HEADER.match(line) or _LIST_ITEM.match(line))
        if not stripped or structural or prev_header:
            if block_start is not None:
                blocks.append((offset + block_start, offset + line_start))
            block_start = None
        if stripped and block_start is None:
            block_start = line_start
        prev_header = bool(stripped and _HEADER.match(line))
    if block_start is not None:
        blocks.append((offset + block_start, offset + pos))
    return blocks


def _trim(text: str, start: int, end: int) -> Span | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if start < end else None


def segment(text: str, splitter: SentenceSplitter = rule_sentences) -> list[Piece]:
    """Split ``text`` into ``(sep_before, segment)`` pieces (see the module docstring)."""
    body = text.rstrip()
    units: list[Span] = []
    cursor = 0
    regions: list[tuple[int, int, bool]] = []
    for m in _PROTECTED.finditer(body):
        regions.append((cursor, m.start(), False))
        regions.append((m.start(), m.end(), True))
        cursor = m.end()
    regions.append((cursor, len(body), False))
    for start, end, protected in regions:
        if protected:
            units.append((start, end))
            continue
        for b_start, b_end in _blocks(body[start:end], start):
            units.extend((b_start + s, b_start + e) for s, e in splitter(body[b_start:b_end]))
    pieces: list[Piece] = []
    prev_end = 0
    for start, end in units:
        trimmed = _trim(body, start, end)
        if trimmed is None:
            continue
        s, e = trimmed
        pieces.append((body[prev_end:s], body[s:e]))
        prev_end = e
    return pieces


def segment_spans(pieces: Sequence[Piece]) -> list[Span]:
    """Character spans of ``pieces`` in the text they came from."""
    spans: list[Span] = []
    pos = 0
    for sep, seg in pieces:
        start = pos + len(sep)
        spans.append((start, start + len(seg)))
        pos = start + len(seg)
    return spans
