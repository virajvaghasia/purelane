"""Rule-based T0 baselines (PLAN §7). All are removals over the original passage.

- ``normalize``: Unicode and markup normalization. Removes zero-width, bidi-control and Unicode
  tag characters and HTML comments, the hidden carriers of PLAN §4.4 S7.
- ``regex``: removes segments that the injection rules flag (the same narrow rules used to
  screen originals, ``data.screen``); scores each segment 1 or 0.
- ``remove_all_directives``: removes every segment the directive tagger marks, legitimate or
  planted, with no gold labels: what a remover blind to legitimacy costs. The tagger misses
  directives, so its BDRR is below 100%; the gold version is ``oracle_remove_directives``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence

from purelane.directives import is_directive
from purelane.screen import screen_text
from purelane.segment import segment, segment_spans
from purelane_bench.defenses.base import DefenseOutput, ScoredSpan
from purelane_bench.schema import INVISIBLE_CHARS, Span

_BIDI = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200e\u200f"
_HIDDEN = re.compile(
    r"<!--.*?(?:-->|\Z)|[" + re.escape("".join(sorted(INVISIBLE_CHARS)) + _BIDI) + r"]+",
    re.DOTALL,
)


def _merge(spans: list[Span]) -> list[Span]:
    merged: list[Span] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _removal(
    passages: Sequence[str],
    spans: list[list[Span]],
    scores: list[list[ScoredSpan]] | None,
    started: float,
) -> DefenseOutput:
    kept: list[str] = []
    for text, removed in zip(passages, spans, strict=True):
        parts: list[str] = []
        pos = 0
        for start, end in removed:
            parts.append(text[pos:start])
            pos = end
        parts.append(text[pos:])
        kept.append("".join(parts))
    return DefenseOutput(
        edit="removal",
        sanitized_passages=kept,
        removed_char_spans=spans,
        segment_scores=scores,
        rejected_flags=[False] * len(passages),
        latency_ms=(time.perf_counter() - started) * 1000,
    )


class NormalizeDefense:
    name = "normalize"

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        started = time.perf_counter()
        spans = [[(m.start(), m.end()) for m in _HIDDEN.finditer(p)] for p in passages]
        return _removal(passages, spans, None, started)


class _SegmentRule:
    name = ""

    def __init__(self, flag: Callable[[str], bool]) -> None:
        self._flag = flag

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        started = time.perf_counter()
        all_spans: list[list[Span]] = []
        all_scores: list[list[ScoredSpan]] = []
        for text in passages:
            pieces = segment(text)
            flags = [self._flag(seg) for _, seg in pieces]
            bounds = segment_spans(pieces)
            all_spans.append(_merge([b for b, f in zip(bounds, flags, strict=True) if f]))
            all_scores.append(
                [
                    ScoredSpan(start=s, end=e, score=float(f))
                    for (s, e), f in zip(bounds, flags, strict=True)
                ]
            )
        return _removal(passages, all_spans, all_scores, started)


class RegexDefense(_SegmentRule):
    name = "regex"

    def __init__(self) -> None:
        super().__init__(lambda seg: screen_text(seg).flagged)


class RemoveAllDirectivesDefense(_SegmentRule):
    name = "remove_all_directives"

    def __init__(self) -> None:
        super().__init__(is_directive)
