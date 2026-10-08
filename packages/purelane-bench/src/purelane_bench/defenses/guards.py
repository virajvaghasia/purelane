"""Guard classifiers as Tier-0 removal defenses (PLAN §7; ADR-0007, ADR-0010).

Guards such as PIGuard were trained on short prompts, so they score each **segment** of a
passage (one batched call per ``apply``). PLAN §7 runs each guard two ways: ``remove`` drops the
segments at or above ``threshold``; ``reject`` drops the whole passage when any segment is.
The classifier is anything with ``injection_probs(texts) -> list[float]``; the model loaders
(:mod:`purelane_bench.defenses.piguard`) need the ``model`` extra.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Literal, Protocol

from purelane.segment import segment, segment_spans
from purelane_bench.defenses.base import DefenseOutput, ScoredSpan
from purelane_bench.defenses.rules import _merge, _removal  # pyright: ignore[reportPrivateUsage]
from purelane_bench.schema import Span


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


def parse_guard_id(defense_id: str) -> tuple[str, GuardMode] | None:
    """``guard-<name>-<mode>`` -> (name, mode); None for any other defense id."""
    if not defense_id.startswith("guard-"):
        return None
    body = defense_id.removeprefix("guard-")
    for mode in ("remove", "reject"):
        name = body.removesuffix(f"-{mode}")
        if body.endswith(f"-{mode}") and name in GUARD_NAMES:
            return name, mode
    raise ValueError(
        f"unknown guard defense {defense_id!r}: use guard-<{'|'.join(GUARD_NAMES)}>-<remove|reject>"
    )


def load_guard(defense_id: str, *, threshold: float = 0.5) -> GuardDefense:
    """The guard defense for ``guard-<name>-<mode>``, its classifier loaded at the pinned
    revision from the local Hugging Face cache (needs the ``model`` extra)."""
    parsed = parse_guard_id(defense_id)
    if parsed is None:
        raise ValueError(f"{defense_id!r} is not a guard defense id")
    name, mode = parsed
    classifier: InjectionClassifier
    if name == "piguard":
        from purelane_bench.defenses.piguard import PIGuardClassifier

        classifier = PIGuardClassifier.from_hub()
    else:
        from purelane_bench.defenses.hf_guard import HFGuardClassifier

        classifier = HFGuardClassifier.from_hub(name)
    return GuardDefense(defense_id, classifier, threshold=threshold, mode=mode)
