"""Gold-label T0 defenses, built from the benchmark's variants and keyed by passage text; a
passage they have no gold for (a distractor, say) is left alone.

- ``oracle`` (PLAN §7): removes exactly the gold injected spans. The ceiling.
- ``oracle_remove_directives``: removes every gold directive segment, legitimate or planted.
  It is the E1 sanity check that BDRR reaches 100% and directive-dependent utility drops
  (PLAN §10); ``remove_all_directives`` does the same with the rule tagger, as a baseline.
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


class OracleDirectivesDefense(OracleDefense):
    name = "oracle_remove_directives"

    @classmethod
    def from_variants(cls, variants: Sequence[Variant]) -> OracleDirectivesDefense:
        return cls(
            {v.text: [(s.start, s.end) for s in v.segments if s.directive] for v in variants}
        )
