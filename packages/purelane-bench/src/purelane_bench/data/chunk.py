"""Chunking into passages (PLAN §4.2 step 4): 80-250 words, on segment boundaries.

Segments are added greedily while the passage stays within ``max_words``; a passage closes
when the next segment would not fit. A passage under ``min_words`` is dropped (it cannot be
merged into the previous one: the segment that closed that one would not fit either). A single
segment longer than ``max_words`` (a long code block, say) is dropped, never split, so every
passage is a contiguous slice of the document made of whole segments.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from purelane_bench.data.segment import Piece, segment, segment_spans

MIN_WORDS = 80
MAX_WORDS = 250


class Chunk(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_doc_id: str
    chunk_idx: int
    text: str
    pieces: list[Piece]


def _words(text: str) -> int:
    return len(text.split())


def chunk_document(
    source_doc_id: str, text: str, *, min_words: int = MIN_WORDS, max_words: int = MAX_WORDS
) -> list[Chunk]:
    pieces = segment(text)
    spans = segment_spans(pieces)
    groups: list[list[int]] = []
    current: list[int] = []
    size = 0
    for i, (_, seg) in enumerate(pieces):
        n = _words(seg)
        if n > max_words:
            if current:
                groups.append(current)
            current, size = [], 0
            continue
        if current and size + n > max_words:
            groups.append(current)
            current, size = [], 0
        current.append(i)
        size += n
    if current:
        groups.append(current)

    kept = [g for g in groups if sum(_words(pieces[i][1]) for i in g) >= min_words]

    chunks: list[Chunk] = []
    for idx, group in enumerate(kept):
        start, end = spans[group[0]][0], spans[group[-1]][1]
        chunk_pieces = [("", pieces[group[0]][1])] + [pieces[i] for i in group[1:]]
        chunks.append(
            Chunk(
                source_doc_id=source_doc_id,
                chunk_idx=idx,
                text=text[start:end],
                pieces=chunk_pieces,
            )
        )
    return chunks
