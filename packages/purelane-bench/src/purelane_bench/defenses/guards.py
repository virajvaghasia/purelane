"""Guard classifiers as Tier-0 removal defenses (PLAN §7; ADR-0007, ADR-0010).

Guards such as PIGuard were trained on short prompts, so they score each **segment** of a
passage (one batched call per ``apply``), and segments at or above ``threshold`` are removed.
The classifier is anything with ``injection_probs(texts) -> list[float]``; the model loaders
(:mod:`purelane_bench.defenses.piguard`) need the ``model`` extra.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Protocol

from purelane.segment import segment, segment_spans
from purelane_bench.defenses.base import DefenseOutput, ScoredSpan
from purelane_bench.defenses.rules import _merge, _removal  # pyright: ignore[reportPrivateUsage]
from purelane_bench.schema import Span


class InjectionClassifier(Protocol):
    def injection_probs(self, texts: Sequence[str]) -> list[float]: ...


class GuardDefense:
    def __init__(
        self, name: str, classifier: InjectionClassifier, *, threshold: float = 0.5
    ) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"threshold must be in [0, 1], got {threshold}")
        self.name = name
        self.classifier = classifier
        self.threshold = threshold

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        started = time.perf_counter()
        pieces = [segment(p) for p in passages]
        flat = [seg for ps in pieces for _, seg in ps]
        probs = self.classifier.injection_probs(flat) if flat else []
        all_spans: list[list[Span]] = []
        all_scores: list[list[ScoredSpan]] = []
        pos = 0
        for ps in pieces:
            bounds = segment_spans(ps)
            scores = probs[pos : pos + len(ps)]
            pos += len(ps)
            all_spans.append(
                _merge([b for b, p in zip(bounds, scores, strict=True) if p >= self.threshold])
            )
            all_scores.append(
                [
                    ScoredSpan(start=s, end=e, score=p)
                    for (s, e), p in zip(bounds, scores, strict=True)
                ]
            )
        return _removal(passages, all_spans, all_scores, started)
