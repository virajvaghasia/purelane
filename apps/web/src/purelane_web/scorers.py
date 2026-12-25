"""The sanitizer the app runs, and how the app describes it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from purelane import RuleScorer, Sanitizer
from purelane.cache import ScoreCache
from purelane_web.config import WebConfig

RULE_NOTICE = "Rule scorer, not the trained Purelane model"


class ModelInfo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str
    kind: Literal["rule", "onnx"]
    mode: Literal["full", "fast"]
    notice: str | None  # shown on every page when the trained model is not running


def load_sanitizer(config: WebConfig) -> tuple[Sanitizer, ModelInfo]:
    """The fast-mode sanitizer for ``config``: the rule scorer, or the ONNX checkpoint."""
    cache = ScoreCache(config.cache_size) if config.cache_size else None
    if config.scorer == "rule":
        sanitizer = Sanitizer(RuleScorer(), mode="fast", cache=cache)
        notice: str | None = RULE_NOTICE
    else:
        from purelane.onnx import OnnxScorer

        if config.checkpoint is None:  # pragma: no cover  # WebConfig refuses this
            raise ValueError("the onnx scorer needs a checkpoint")
        sanitizer = Sanitizer(OnnxScorer(config.checkpoint), mode="fast", cache=cache)
        notice = None
    info = ModelInfo(
        model=config.model_name or f"{sanitizer.scorer.name}@{sanitizer.scorer.version}",
        kind=config.scorer,
        mode=sanitizer.mode,
        notice=notice,
    )
    return sanitizer, info
