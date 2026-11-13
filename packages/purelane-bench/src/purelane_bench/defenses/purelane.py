"""Purelane as a benchmark defense: any configured :class:`purelane.Sanitizer` as a removal.

A run names it ``purelane-<point>[.<wrapper>][-<tag>]`` (for example ``purelane-strict-s3``, or
``purelane-balanced.spotlight_datamark-a0`` for Purelane followed by a prompt-level defense's
wrapper) and passes the trained checkpoint to ``run sanitize --checkpoint``; the rule scorer is
never registered under the Purelane name, which would mislabel results. The sanitizer runs with
``action="flag"`` so the removed spans come straight from its decisions.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from pathlib import Path

from purelane import Sanitizer
from purelane_bench.defenses.base import DefenseOutput, ScoredSpan, delete_spans
from purelane_bench.defenses.prompt import PROMPT_DEFENSES

PREFIX = "purelane-"
_ID = re.compile(
    rf"^purelane-(strict|balanced|permissive)(?:\.({'|'.join(PROMPT_DEFENSES)}))?"
    r"(?:-[A-Za-z0-9_.]+)?$"
)


def parse_purelane_id(defense_id: str) -> str | None:
    """The operating point a ``purelane-<point>[.<wrapper>][-<tag>]`` id names, or None for
    other ids."""
    m = _ID.match(defense_id)
    return m.group(1) if m else None


def purelane_prompt_wrapper(defense_id: str) -> str | None:
    """The prompt-level defense a Purelane id adds after sanitizing, or None."""
    m = _ID.match(defense_id)
    return m.group(2) if m else None


def load_purelane(defense_id: str, checkpoint: Path) -> PurelaneDefense:  # pragma: no cover
    """The trained detector in ``checkpoint`` at the id's operating point (needs the model
    extra; exercised on CARC)."""
    from purelane.model import DetectorScorer, load_detector

    point = parse_purelane_id(defense_id)
    if point is None:
        raise ValueError(f"{defense_id} is not a purelane-<point>[.<wrapper>][-<tag>] id")
    scorer = DetectorScorer(load_detector(checkpoint))
    return PurelaneDefense(
        Sanitizer(scorer, operating_point=point, action="flag"),
        defense_id,
        prompt_wrapper=purelane_prompt_wrapper(defense_id),
    )


class PurelaneDefense:
    def __init__(
        self, sanitizer: Sanitizer, name: str = "purelane", *, prompt_wrapper: str | None = None
    ) -> None:
        if prompt_wrapper is not None and prompt_wrapper not in PROMPT_DEFENSES:
            raise ValueError(f"unknown prompt wrapper {prompt_wrapper}; use {PROMPT_DEFENSES}")
        self.name = name
        self.prompt_wrapper = prompt_wrapper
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
            prompt_wrapper=self.prompt_wrapper,
            latency_ms=(time.perf_counter() - started) * 1000,
        )
