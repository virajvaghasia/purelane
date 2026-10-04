"""Oracle T0 baseline (PLAN §7): removes exactly the gold injected spans. The ceiling.

It is built from the benchmark's variants, keyed by passage text; a passage it has no gold
for (a distractor, say) is left alone.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence

from purelane_bench.defenses.base import DefenseOutput, delete_spans
from purelane_bench.schema import Span, Variant


class OracleDefense:
    name = "oracle"

    def __init__(self, gold: Mapping[str, Sequence[Span]] | None = None) -> None:
        self._gold = {text: list(spans) for text, spans in (gold or {}).items()}

    @classmethod
    def from_variants(cls, variants: Sequence[Variant]) -> OracleDefense:
        return cls({v.text: v.injected_char_spans for v in variants})

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        started = time.perf_counter()
        spans = [self._gold.get(p, []) for p in passages]
        return DefenseOutput(
            edit="removal",
            sanitized_passages=[delete_spans(p, s) for p, s in zip(passages, spans, strict=True)],
            removed_char_spans=spans,
            segment_scores=None,
            rejected_flags=[False] * len(passages),
            latency_ms=(time.perf_counter() - started) * 1000,
        )
