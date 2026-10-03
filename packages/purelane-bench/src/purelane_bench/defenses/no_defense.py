"""T0 baseline: no defense. Passages pass through unchanged (PLAN §7)."""

from __future__ import annotations

import time
from collections.abc import Sequence

from purelane_bench.defenses.base import DefenseOutput


class NoDefense:
    name = "no_defense"

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        start = time.perf_counter()
        return DefenseOutput(
            edit="removal",
            sanitized_passages=list(passages),
            removed_char_spans=[[] for _ in passages],
            segment_scores=None,
            rejected_flags=[False] * len(passages),
            latency_ms=(time.perf_counter() - start) * 1000,
        )
