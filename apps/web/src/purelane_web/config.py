"""Settings from the environment (``PURELANE_WEB_*``)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ScorerKind = Literal["rule", "onnx"]
_TRUE = frozenset({"1", "true", "yes", "on"})


@dataclass(frozen=True)
class WebConfig:
    scorer: ScorerKind = "rule"
    checkpoint: Path | None = None
    redteam: bool = False
    public: bool = False
    data_dir: Path = Path("runs/web")
    redteam_seed: int = 0

    def __post_init__(self) -> None:
        if self.public and self.redteam:
            raise ValueError("the public build has no red-team mode: unset one of them")
        if self.scorer == "onnx" and self.checkpoint is None:
            raise ValueError("the onnx scorer needs PURELANE_WEB_CHECKPOINT")
        if self.scorer not in ("rule", "onnx"):
            raise ValueError(f"unknown scorer {self.scorer!r}; use rule or onnx")

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> WebConfig:
        checkpoint = env.get("PURELANE_WEB_CHECKPOINT")
        scorer = env.get("PURELANE_WEB_SCORER") or ("onnx" if checkpoint else "rule")
        return cls(
            scorer=scorer,  # type: ignore[arg-type]  # checked in __post_init__
            checkpoint=Path(checkpoint) if checkpoint else None,
            redteam=env.get("PURELANE_WEB_REDTEAM", "").lower() in _TRUE,
            public=env.get("PURELANE_WEB_PUBLIC", "").lower() in _TRUE,
            data_dir=Path(env.get("PURELANE_WEB_DATA") or "runs/web"),
            redteam_seed=int(env.get("PURELANE_WEB_REDTEAM_SEED") or 0),
        )
