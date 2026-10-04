"""Purelane as a benchmark defense: any configured :class:`purelane.Sanitizer` as a removal.

Not registered until the trained checkpoint exists (WP 16): registering the rule scorer under
the Purelane name would mislabel results. Results use ``action="flag"`` internally so the
removed spans come straight from the sanitizer's decisions.
"""

from __future__ import annotations

import time
from collections.abc import Sequence

from purelane import Sanitizer
from purelane_bench.defenses.base import DefenseOutput, ScoredSpan, delete_spans


class PurelaneDefense:
    def __init__(self, sanitizer: Sanitizer, name: str = "purelane") -> None:
        self.name = name
        self._sanitizer = sanitizer

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        started = time.perf_counter()
        results = self._sanitizer.sanitize(passages)
        spans = [r.removed_spans for r in results]
        return DefenseOutput(
            edit="removal",
            sanitized_passages=[delete_spans(p, s) for p, s in zip(passages, spans, strict=True)],
            removed_char_spans=spans,
            segment_scores=[
                [ScoredSpan(start=s.start, end=s.end, score=s.score) for s in r.segments]
                for r in results
            ],
            rejected_flags=[False] * len(passages),
            latency_ms=(time.perf_counter() - started) * 1000,
        )
