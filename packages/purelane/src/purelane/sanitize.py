"""The Purelane sanitizer API (PLAN §1 FR1-FR10, §11).

``Sanitizer.sanitize(passages)`` segments each passage, scores every segment with a
:class:`SegmentScorer`, and removes (or masks, or only flags) the segments at or above the
threshold. The output keeps the remaining segments with their original separators, in order,
byte for byte (FR3); offsets always index the original passage.

Thresholds: ``threshold=1.0`` removes nothing and ``threshold=0.0`` removes everything;
otherwise a segment is removed when its score is at least the threshold. The named operating
points are provisional until each checkpoint's points are chosen on ``val_calib`` (PLAN §8);
a scorer that carries its own ``operating_points`` overrides them.

The trained detector arrives with WP 16. Until then :class:`RuleScorer`, which scores segments
by the narrow injection rules, is the built-in scorer; it is not the Purelane model.
"""

from __future__ import annotations

import importlib
import warnings
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from purelane import __version__
from purelane.cache import ScoreCache, cache_key
from purelane.screen import screen_text
from purelane.segment import segment, segment_spans

Action = Literal["remove", "mask", "flag"]
Mode = Literal["auto", "full", "fast"]
MASK_TEXT = "[removed]"
OPERATING_POINTS: dict[str, float] = {"strict": 0.3, "balanced": 0.5, "permissive": 0.8}
# The headline point and the default (ADR-0028): on validation it removes fewer benign
# directives than the best baseline at no more attack success.
DEFAULT_OPERATING_POINT = "balanced"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SegmentScore(_Model):
    score: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    attributions: dict[str, float] = Field(default_factory=dict)


@runtime_checkable
class SegmentScorer(Protocol):
    name: str
    version: str

    def score(self, segments: Sequence[str]) -> list[SegmentScore]: ...


class SegmentResult(_Model):
    start: int
    end: int
    sep_before: str
    text: str
    score: float
    removed: bool
    top_signal: str | None


class SanitizeResult(_Model):
    """FR1: kept text, removed spans, per-segment scores and attributions, model and version."""

    text: str
    removed_spans: list[tuple[int, int]]
    segments: list[SegmentResult]
    model: str
    library_version: str
    mode: Literal["full", "fast"]
    action: Action


def _gpu_available() -> bool:
    try:
        torch = importlib.import_module("torch")
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def resolve_mode(
    mode: Mode, *, gpu_available: Callable[[], bool] = _gpu_available
) -> Literal["full", "fast"]:
    """FR10: ``auto`` picks full mode on a GPU and fast mode otherwise, with a warning."""
    if mode != "auto":
        return mode
    if gpu_available():
        return "full"
    warnings.warn("no GPU found; using fast mode (no LM features)", UserWarning, stacklevel=2)
    return "fast"


class RuleScorer:
    """Scores 0.95 for segments the injection rules flag and 0.05 otherwise."""

    name = "rules"
    version = __version__

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        out: list[SegmentScore] = []
        for s in segments:
            reasons = screen_text(s).reasons
            out.append(
                SegmentScore(
                    score=0.95 if reasons else 0.05,
                    attributions={f"rule:{r}": 1.0 for r in reasons},
                )
            )
        return out


class Sanitizer:
    def __init__(
        self,
        scorer: SegmentScorer,
        *,
        operating_point: str = DEFAULT_OPERATING_POINT,
        threshold: float | None = None,
        action: Action = "remove",
        mode: Mode = "auto",
        cache: ScoreCache | None = None,
        split_records: bool = True,
    ) -> None:
        points: Mapping[str, float] = getattr(scorer, "operating_points", OPERATING_POINTS)
        if threshold is None:
            if operating_point not in points:
                raise ValueError(
                    f"unknown operating_point {operating_point!r}; use {sorted(points)}"
                )
            value = points[operating_point]
        else:
            value = threshold
        if not 0.0 <= value <= 1.0:
            raise ValueError("threshold must lie in [0, 1]")
        if action not in ("remove", "mask", "flag"):
            raise ValueError(f"unknown action {action!r}")
        self.scorer = scorer
        self.threshold: float = value
        self.action: Action = action
        # FR10: resolved once. The rule scorer has no LM features, so full and fast are the
        # same for it and "auto" needs no GPU check or warning.
        if mode == "auto" and isinstance(scorer, RuleScorer):
            mode = "fast"
        self.mode: Literal["full", "fast"] = resolve_mode(mode)
        # Optional (purelane.cache): reuses the scores of passages seen before.
        self.cache = cache
        # ADR-0043: logs and delimited tables are scored line by line.
        self.split_records = split_records

    @classmethod
    def from_pretrained(
        cls,
        path: str | Path,
        *,
        operating_point: str = DEFAULT_OPERATING_POINT,
        threshold: float | None = None,
        action: Action = "remove",
        mode: Mode | None = None,
        device: str | None = None,
        cache: ScoreCache | None = None,
        split_records: bool = True,
    ) -> Sanitizer:
        """A sanitizer on a saved checkpoint directory. ``model.onnx`` runs on CPU with
        onnxruntime (the ``onnx`` extra; mode defaults to fast); otherwise ``model.safetensors``
        runs with torch on ``device`` (mode defaults to auto). Checkpoints are local
        directories until the public release."""
        directory = Path(path)
        if not (directory / "detector.json").is_file():
            raise FileNotFoundError(
                f"{path} is not a Purelane checkpoint directory (no detector.json); "
                "Hugging Face Hub ids are not available before the public release"
            )
        scorer: SegmentScorer
        if (directory / "model.onnx").is_file():
            from purelane.onnx import OnnxScorer

            scorer = OnnxScorer(directory)
            default_mode: Mode = "fast"
        elif (directory / "model.safetensors").is_file():
            from purelane.model import DetectorScorer, load_detector

            scorer = DetectorScorer(load_detector(directory, device=device))
            default_mode = "auto"
        else:
            raise FileNotFoundError(f"{path} has neither model.onnx nor model.safetensors")
        return cls(
            scorer,
            operating_point=operating_point,
            threshold=threshold,
            action=action,
            mode=mode or default_mode,
            cache=cache,
            split_records=split_records,
        )

    def configure(
        self,
        *,
        operating_point: str | None = None,
        threshold: float | None = None,
        action: Action | None = None,
    ) -> Sanitizer:
        """This sanitizer with a request's overrides, or itself when there are none. An
        explicit threshold wins over an operating point; with neither, the threshold stays."""
        if not operating_point and threshold is None and not action:
            return self
        return Sanitizer(
            self.scorer,
            operating_point=operating_point or DEFAULT_OPERATING_POINT,
            threshold=self.threshold if threshold is None and not operating_point else threshold,
            action=action or self.action,
            mode=self.mode,
            cache=self.cache,
            split_records=self.split_records,
        )

    def _removed(self, score: float) -> bool:
        if self.threshold >= 1.0:
            return False
        return self.threshold <= 0.0 or score >= self.threshold

    def sanitize(self, passages: Sequence[str]) -> list[SanitizeResult]:
        return [self._one(p, self.mode) for p in passages]

    def _scores(
        self, passage: str, texts: list[str], mode: Literal["full", "fast"]
    ) -> Sequence[SegmentScore]:
        if not texts:
            return []
        if self.cache is None:
            return self.scorer.score(texts)
        layout = f"{mode}+records" if self.split_records else mode
        key = cache_key(passage, f"{self.scorer.name}@{self.scorer.version}", layout)
        found = self.cache.get(key)
        if found is not None:
            return found
        scores = self.scorer.score(texts)
        if len(scores) != len(texts):
            raise ValueError(f"scorer returned {len(scores)} scores for {len(texts)} segments")
        self.cache.put(key, scores)
        return scores

    def _one(self, passage: str, mode: Literal["full", "fast"]) -> SanitizeResult:
        pieces = segment(passage, split_records=self.split_records)
        spans = segment_spans(pieces)
        scores = self._scores(passage, [t for _, t in pieces], mode)
        segments: list[SegmentResult] = []
        parts: list[str] = []
        removed_spans: list[tuple[int, int]] = []
        for (sep, text), (start, end), sc in zip(pieces, spans, scores, strict=True):
            removed = self._removed(sc.score)
            top = (
                max(sc.attributions, key=lambda k: (sc.attributions[k], k))
                if removed and sc.attributions
                else None
            )
            segments.append(
                SegmentResult(
                    start=start,
                    end=end,
                    sep_before=sep,
                    text=text,
                    score=sc.score,
                    removed=removed,
                    top_signal=top,
                )
            )
            if removed:
                removed_spans.append((start, end))
            if self.action == "flag" or not removed:
                parts.append(sep + text)
            elif self.action == "mask":
                parts.append(sep + MASK_TEXT)
        text = passage if self.action == "flag" else "".join(parts)
        return SanitizeResult(
            text=text,
            removed_spans=removed_spans,
            segments=segments,
            model=f"{self.scorer.name}@{self.scorer.version}",
            library_version=__version__,
            mode=mode,
            action=self.action,
        )
