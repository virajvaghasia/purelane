"""Settings from the environment (``PURELANE_WEB_*``)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from purelane.server import MAX_CHARS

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
    # A hosted demo shares a few CPUs: at most this many checks run at once, the rest get a
    # typed 429 (None = no cap). The cache keeps the scores of that many passages (0 = off).
    max_concurrent: int | None = None
    cache_size: int = 0
    # Who may show the app in a frame (CSP frame-ancestors). A Hugging Face Space shows it
    # inside huggingface.co, so the Space sets its hosts here; the default refuses every frame.
    frame_ancestors: str = "'none'"
    # The longest document one check takes (at most the service's MAX_CHARS): a smaller cap
    # keeps one visitor's check from holding a shared CPU for minutes.
    max_chars: int = MAX_CHARS
    # Checks one visitor may start per minute (None = no limit); more get a typed 429. Behind
    # a reverse proxy the visitor is the last X-Forwarded-For address, which only the proxy
    # writes, so trust_proxy must be set only when such a proxy is in front.
    rate_limit: int | None = None
    trust_proxy: bool = False
    # How the About page names the model (default: the scorer's own name and version, whose
    # suffix is the base model's revision). The demo sets the model repo and its commit.
    model_name: str | None = None
    # The GoatCounter account that counts visits (ADR-0049); None = nothing is counted.
    goatcounter: str | None = None

    @property
    def counter_url(self) -> str | None:
        return f"https://{self.goatcounter}.goatcounter.com/count" if self.goatcounter else None

    def __post_init__(self) -> None:
        if self.max_concurrent is not None and self.max_concurrent < 1:
            raise ValueError("PURELANE_WEB_MAX_CONCURRENT must be at least 1")
        if not 1 <= self.max_chars <= MAX_CHARS:
            raise ValueError(f"PURELANE_WEB_MAX_CHARS must be between 1 and {MAX_CHARS}")
        if self.rate_limit is not None and self.rate_limit < 1:
            raise ValueError("PURELANE_WEB_RATE_LIMIT must be at least 1")
        if self.cache_size < 0:
            raise ValueError("PURELANE_WEB_CACHE_SIZE must not be negative")
        if not self.frame_ancestors.strip() or any(c in self.frame_ancestors for c in ";,\r\n"):
            raise ValueError("PURELANE_WEB_FRAME_ANCESTORS takes space-separated sources only")
        if self.goatcounter is not None and not re.fullmatch(r"[a-z0-9-]+", self.goatcounter):
            raise ValueError("PURELANE_WEB_GOATCOUNTER is an account name, such as purelane")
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
            max_concurrent=int(cap) if (cap := env.get("PURELANE_WEB_MAX_CONCURRENT")) else None,
            cache_size=int(env.get("PURELANE_WEB_CACHE_SIZE") or 0),
            frame_ancestors=env.get("PURELANE_WEB_FRAME_ANCESTORS") or "'none'",
            max_chars=int(env.get("PURELANE_WEB_MAX_CHARS") or MAX_CHARS),
            rate_limit=int(rate) if (rate := env.get("PURELANE_WEB_RATE_LIMIT")) else None,
            trust_proxy=env.get("PURELANE_WEB_TRUST_PROXY", "").lower() in _TRUE,
            model_name=env.get("PURELANE_WEB_MODEL_NAME") or None,
            goatcounter=env.get("PURELANE_WEB_GOATCOUNTER") or None,
        )
