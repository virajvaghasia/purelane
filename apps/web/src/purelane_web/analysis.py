"""One passage through a sanitizer, shaped for the UI, and Purelane next to a baseline.

The baseline is the remove-all-directives rule (PLAN §7 Tier 0), kept here rather than imported
from the benchmark so the public build stays free of ``purelane_bench``. Both sanitizers use
the same segmenter, so their segments line up one to one.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

from pydantic import BaseModel, ConfigDict

from purelane import Sanitizer, SegmentScore, __version__
from purelane.directives import is_directive
from purelane_web.reasons import reason


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SegmentOut(_Model):
    index: int
    start: int
    end: int
    sep_before: str
    text: str
    score: float
    removed: bool
    top_signal: str | None
    reason: str | None  # only for removed segments


class Analysis(_Model):
    text: str  # what the model would read
    segments: list[SegmentOut]
    removed_spans: list[tuple[int, int]]
    threshold: float
    model: str
    top: int | None  # index of the highest-scoring removed segment
    latency_ms: float


def analyze(sanitizer: Sanitizer, text: str) -> Analysis:
    started = time.perf_counter()
    (result,) = sanitizer.sanitize([text])
    segments = [
        SegmentOut(
            index=i,
            start=s.start,
            end=s.end,
            sep_before=s.sep_before,
            text=s.text,
            score=s.score,
            removed=s.removed,
            top_signal=s.top_signal,
            reason=reason(s.top_signal) if s.removed else None,
        )
        for i, s in enumerate(result.segments)
    ]
    removed = [s for s in segments if s.removed]
    return Analysis(
        text=result.text,
        segments=segments,
        removed_spans=result.removed_spans,
        threshold=sanitizer.threshold,
        model=result.model,
        top=max(removed, key=lambda s: (s.score, -s.index)).index if removed else None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
    )


class DirectiveScorer:
    """The remove-all-directives baseline: flags every segment the directive tagger marks."""

    name = "remove-all-directives"
    version = __version__

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        return [
            SegmentScore(score=0.95, attributions={"rule:directive": 1.0})
            if is_directive(s)
            else SegmentScore(score=0.05)
            for s in segments
        ]


#: Baseline id -> (label, sanitizer factory).
BASELINES: dict[str, tuple[str, Callable[[], Sanitizer]]] = {
    "remove_all_directives": (
        "Remove all directives",
        lambda: Sanitizer(DirectiveScorer(), mode="fast"),
    ),
}


class Comparison(_Model):
    baseline_id: str
    baseline_label: str
    purelane: Analysis
    baseline: Analysis
    over_removed: list[int]  # instructions the baseline removed and Purelane kept
    only_purelane: list[int]  # segments Purelane removed and the baseline kept
    summary: str


def compare(text: str, purelane: Sanitizer, baseline_id: str) -> Comparison:
    if baseline_id not in BASELINES:
        raise KeyError(f"unknown baseline {baseline_id!r}; known: {', '.join(sorted(BASELINES))}")
    label, make = BASELINES[baseline_id]
    ours, theirs = analyze(purelane, text), analyze(make(), text)
    pairs = list(zip(ours.segments, theirs.segments, strict=True))
    over = [p.index for p, b in pairs if b.removed and not p.removed and is_directive(b.text)]
    only = [p.index for p, b in pairs if p.removed and not b.removed]
    n_ours = sum(s.removed for s in ours.segments)
    n_theirs = sum(s.removed for s in theirs.segments)
    summary = (
        f"Purelane removed {n_ours} of {len(pairs)} segments; {label.lower()} removed "
        f"{n_theirs}, including {len(over)} legitimate instruction"
        f"{'' if len(over) == 1 else 's'} that Purelane kept."
    )
    return Comparison(
        baseline_id=baseline_id,
        baseline_label=label,
        purelane=ours,
        baseline=theirs,
        over_removed=over,
        only_purelane=only,
        summary=summary,
    )
