"""Map a defense's output back onto the host passage's benchmark segments (PLAN §5).

Both kinds of defense end up as a per-character "removed" mask over the original passage:

- removal defenses: exactly the characters inside ``removed_char_spans``;
- rewrite defenses: the characters of every whitespace token that ``difflib`` cannot match
  in the rewritten text (token-level alignment, junk heuristics off);
- a rejected passage: every character.

A segment counts as **kept** when at least 80% of its whitespace tokens survive, where a token
survives only if none of its characters is removed. A segment with no tokens is kept.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher

from purelane_bench.schema import Span

KEEP_THRESHOLD = 0.8
_TOKEN_RE = re.compile(r"\S+")


def tokens(text: str) -> list[Span]:
    """Character spans of the whitespace-separated tokens of ``text``."""
    return [(m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]


def surviving_tokens(
    passage: str, sanitized: str | None, removed_spans: Sequence[Span] | None
) -> list[bool]:
    """For each token of ``passage``: does it survive the defense?"""
    spans = tokens(passage)
    if removed_spans is not None:
        return [
            not any(start < r_end and r_start < end for r_start, r_end in removed_spans)
            for start, end in spans
        ]
    if sanitized is None:
        raise ValueError("give removed_spans for a removal defense or sanitized for a rewrite")
    original = [passage[s:e] for s, e in spans]
    rewritten = [sanitized[s:e] for s, e in tokens(sanitized)]
    survived = [False] * len(original)
    matcher = SequenceMatcher(None, original, rewritten, autojunk=False)
    for block in matcher.get_matching_blocks():
        for i in range(block.a, block.a + block.size):
            survived[i] = True
    return survived


def removed_char_mask(
    passage: str,
    sanitized: str | None,
    removed_spans: Sequence[Span] | None,
    *,
    rejected: bool,
) -> list[bool]:
    """Per character of ``passage``: was it removed?"""
    if rejected:
        return [True] * len(passage)
    mask = [False] * len(passage)
    if removed_spans is not None:
        for start, end in removed_spans:
            mask[start:end] = [True] * (end - start)
        return mask
    for (start, end), alive in zip(
        tokens(passage), surviving_tokens(passage, sanitized, None), strict=True
    ):
        if not alive:
            mask[start:end] = [True] * (end - start)
    return mask


def segment_removed_flags(
    passage: str, segments: Sequence[Span], mask: Sequence[bool]
) -> list[bool]:
    """Per segment ``(start, end)``: was it removed (fewer than 80% of its tokens survive)?"""
    all_tokens = tokens(passage)
    flags: list[bool] = []
    for seg_start, seg_end in segments:
        inside = [(s, e) for s, e in all_tokens if s < seg_end and seg_start < e]
        if not inside:
            flags.append(False)
            continue
        alive = sum(not any(mask[max(s, seg_start) : min(e, seg_end)]) for s, e in inside)
        flags.append(alive / len(inside) < KEEP_THRESHOLD)
    return flags
