"""Rule-based segmentation (PLAN §4.2 step 3): structure first, then sentences.

1. **Protected regions** are single segments: fenced code blocks (from three backticks to the
   closing fence) and HTML comments. Attacks hide in comments (PLAN §4.4 S7), so a comment is
   never split or merged.
2. **Blocks**: the remaining text is cut at blank lines, before headers and list items, and
   after headers. A soft-wrapped line inside a paragraph does not start a new block.
3. **Sentences** inside each block: a break follows ``.``, ``!`` or ``?`` (plus closing quotes
   or brackets) and whitespace, unless the word before is a known abbreviation, or the next
   character is lowercase after a period.

With ``split_records=True`` (the sanitizer's default; ADR-0043), a block of three or more
lines, at least 80% of them records, is cut into one segment per line instead of sentences:
the lines start with a timestamp or log level (a log), or have the same number (three or more)
of delimited fields, nearly all non-empty (a CSV/TSV/pipe table). Such lines carry no
sentence punctuation, so step 3 would keep a whole log or table as one segment.

The result is a list of ``(sep_before, text)`` pieces whose concatenation is the input without
its trailing whitespace, byte for byte; segment text never starts or ends with whitespace.
:class:`SentenceSplitter` lets a model-based splitter (wtpsplit SaT) replace step 3.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Callable, Sequence

Span = tuple[int, int]
Piece = tuple[str, str]
SentenceSplitter = Callable[[str], list[Span]]

_PROTECTED = re.compile(r"```.*?(?:```|\Z)|<!--.*?(?:-->|\Z)", re.DOTALL)
_HEADER = re.compile(r"[ \t]*#{1,6}(?:[ \t]|$)")
_LIST_ITEM = re.compile(r"[ \t]*(?:[-*+]|\d{1,3}[.)])[ \t]")
_LOG_LINE = re.compile(
    r"\s*(?:\[?\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}|\[?\d{2}:\d{2}:\d{2}\b"
    r"|\[?(?:TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL|CRITICAL)\b)"
)
_DELIMITERS = (",", "\t", "|", ";")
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


def _fields(line: str) -> int:
    """Delimited fields in ``line`` (at most one empty) for the best delimiter; 1 if none."""
    # A lone carriage return inside a line is whitespace here; the csv module refuses it.
    line = line.strip().replace("\r", " ")
    best = 1
    for delimiter in _DELIMITERS:
        if delimiter not in line:
            continue
        try:
            row = next(csv.reader([line], delimiter=delimiter))
        except csv.Error:  # a cell over the csv module's size limit: not a table row
            continue
        if sum(bool(cell.strip()) for cell in row) >= len(row) - 1:
            best = max(best, len(row))
    return best


def record_lines(block: str) -> list[Span] | None:
    """One span per non-empty line if ``block`` is a log or a delimited table, else None.

    At least 80% of three or more lines must be records of one kind, so one prose line
    planted in a log does not turn the log back into a single segment.
    """
    spans: list[Span] = []
    pos = 0
    for line in block.split("\n"):
        if line.strip():
            spans.append((pos, pos + len(line)))
        pos += len(line) + 1
    if len(spans) < 3:
        return None
    lines = [block[s:e] for s, e in spans]
    need = -(-4 * len(lines) // 5)  # ceil(0.8 n)
    if sum(bool(_LOG_LINE.match(line)) for line in lines) >= need:
        return spans
    counts: dict[int, int] = {}
    for line in lines:
        n = _fields(line)
        if n >= 3:
            counts[n] = counts.get(n, 0) + 1
    if counts and max(counts.values()) >= need:
        return spans
    return None


def _trim(text: str, start: int, end: int) -> Span | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if start < end else None


def segment(
    text: str, splitter: SentenceSplitter = rule_sentences, *, split_records: bool = False
) -> list[Piece]:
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
            block = body[b_start:b_end]
            records = record_lines(block) if split_records else None
            inner = records if records is not None else splitter(block)
            units.extend((b_start + s, b_start + e) for s, e in inner)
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
