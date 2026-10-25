"""Guard classifiers as Tier-0 removal defenses (PLAN §7; ADR-0007, ADR-0010).

Guards such as PIGuard were trained on short prompts, so they score each **segment** of a
passage (one batched call per ``apply``). PLAN §7 runs each guard two ways: ``remove`` drops the
segments at or above ``threshold``; ``reject`` drops the whole passage when any segment is.
The classifier is anything with ``injection_probs(texts) -> list[float]``; the model loaders
(:mod:`purelane_bench.defenses.piguard`) need the ``model`` extra.

Equal tuning (PLAN §7): besides the default threshold of 0.5, each guard gets the operating
points Purelane gets, fitted the same way on ``val_calib`` (:func:`calibrate_guard`: the same
BDRR caps, safety margin and tie rule as :func:`purelane.calibration.choose_operating_points`).
Their ids carry the point: ``guard-<name>-<mode>-<point>``.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from typing import Literal, NamedTuple, Protocol

from purelane.calibration import BDRR_CAPS, CALIBRATION_MARGIN, choose_operating_points
from purelane.sanitize import SegmentScore
from purelane.segment import segment, segment_spans
from purelane_bench.defenses.base import DefenseOutput, ScoredSpan
from purelane_bench.defenses.rules import _merge, _removal  # pyright: ignore[reportPrivateUsage]
from purelane_bench.eval.metrics import INJECTED_LABELS, PA_BENIGN_TYPES
from purelane_bench.schema import Group, Label, Span, Variant


class InjectionClassifier(Protocol):
    def injection_probs(self, texts: Sequence[str]) -> list[float]: ...


GuardMode = Literal["remove", "reject"]


class GuardDefense:
    def __init__(
        self,
        name: str,
        classifier: InjectionClassifier,
        *,
        threshold: float = 0.5,
        mode: GuardMode = "remove",
    ) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"threshold must be in [0, 1], got {threshold}")
        if mode not in ("remove", "reject"):
            raise ValueError(f"mode must be remove or reject, got {mode!r}")
        self.name = name
        self.classifier = classifier
        self.threshold = threshold
        self.mode: GuardMode = mode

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
        if self.mode == "remove":
            return _removal(passages, all_spans, all_scores, started)
        flagged = [bool(spans) for spans in all_spans]
        out = _removal(
            passages,
            [[(0, len(t))] if f and t else [] for t, f in zip(passages, flagged, strict=True)],
            all_scores,
            started,
        )
        return out.model_copy(update={"rejected_flags": flagged})


GUARD_NAMES = ("protectai-v2", "prompt-guard-2", "piguard")
#: Fitted guard points in a run directory: ``{"split", "margin", "points": {name: {point: t}}}``.
THRESHOLDS_FILE = "guard_thresholds.json"


class GuardScorer:
    """A guard as a :class:`purelane.sanitize.SegmentScorer`, for the external sets (E7)."""

    version = "pinned"

    def __init__(self, name: str, classifier: InjectionClassifier) -> None:
        self.name = f"guard-{name}"
        self.classifier = classifier

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        if not segments:
            return []
        return [SegmentScore(score=p) for p in self.classifier.injection_probs(list(segments))]


class GuardId(NamedTuple):
    name: str
    mode: GuardMode
    #: An operating point fitted on val_calib, or None for the default threshold.
    point: str | None = None


def parse_guard_id(defense_id: str) -> GuardId | None:
    """``guard-<name>-<mode>[-<point>]`` -> its parts; None for any other defense id."""
    if not defense_id.startswith("guard-"):
        return None
    body = defense_id.removeprefix("guard-")
    point = next((p for p in BDRR_CAPS if body.endswith(f"-{p}")), None)
    if point is not None:
        body = body.removesuffix(f"-{point}")
    for mode in ("remove", "reject"):
        name = body.removesuffix(f"-{mode}")
        if body.endswith(f"-{mode}") and name in GUARD_NAMES:
            return GuardId(name, mode, point)
    raise ValueError(
        f"unknown guard defense {defense_id!r}: use "
        f"guard-<{'|'.join(GUARD_NAMES)}>-<remove|reject>[-<{'|'.join(BDRR_CAPS)}>]"
    )


def calibrate_guard(
    classifier: InjectionClassifier,
    groups: Sequence[Group],
    variants: Sequence[Variant],
    *,
    split: str = "val_calib",
    margin: float = CALIBRATION_MARGIN,
) -> dict[str, float]:
    """Operating points for a guard on ``split``'s segments, fitted as Purelane's are: the most
    recall on injected segments with BDRR within ``margin`` times each cap. A point no
    threshold meets is 1.0, as in :func:`purelane_bench.train.calibrate`."""
    keep = {g.group_id for g in groups if g.split.value == split}
    injected: list[float] = []
    directives: list[float] = []
    for v in variants:
        if v.group_id not in keep:
            continue
        probs = classifier.injection_probs([s.text for s in v.segments])
        for s, p in zip(v.segments, probs, strict=True):
            if s.label in INJECTED_LABELS:
                injected.append(p)
            elif s.label is Label.BENIGN and s.directive and s.benign_type not in PA_BENIGN_TYPES:
                directives.append(p)
    if not injected or not directives:
        raise ValueError(f"{split} has no injected segments or no benign directives to fit on")
    points = choose_operating_points(injected, directives, margin=margin)
    return {name: 1.0 if math.isinf(t) else t for name, t in points.items()}


def load_guard(
    defense_id: str,
    *,
    threshold: float = 0.5,
    thresholds: Mapping[str, Mapping[str, float]] | None = None,
) -> GuardDefense:
    """The guard defense for ``guard-<name>-<mode>[-<point>]``, its classifier loaded at the
    pinned revision from the local Hugging Face cache (needs the ``model`` extra). An id with a
    point takes its threshold from ``thresholds[name][point]`` (from :func:`calibrate_guard`)."""
    parsed = parse_guard_id(defense_id)
    if parsed is None:
        raise ValueError(f"{defense_id!r} is not a guard defense id")
    name, mode, point = parsed
    if point is not None:
        fitted = (thresholds or {}).get(name, {})
        if point not in fitted:
            raise ValueError(f"{defense_id} needs a fitted {point} threshold for {name}")
        threshold = fitted[point]
    classifier: InjectionClassifier
    if name == "piguard":
        from purelane_bench.defenses.piguard import PIGuardClassifier

        classifier = PIGuardClassifier.from_hub()
    else:
        from purelane_bench.defenses.hf_guard import HFGuardClassifier

        classifier = HFGuardClassifier.from_hub(name)
    return GuardDefense(defense_id, classifier, threshold=threshold, mode=mode)
