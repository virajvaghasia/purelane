"""The public JSON API under ``/api`` (ADR-0013). Errors share the service's shapes: a typed 413
above the configured character cap (at most :data:`purelane.server.MAX_CHARS`), a typed 422 for
invalid input, a typed 429 ``rate_limited`` when one visitor starts too many checks in a
minute, and a typed 429 ``busy`` when the configured number of checks is already running."""

from __future__ import annotations

import threading
from collections.abc import Generator, Mapping
from contextlib import contextmanager

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field

from purelane import Sanitizer, __version__
from purelane.sanitize import DEFAULT_OPERATING_POINT, OPERATING_POINTS
from purelane.server import PayloadTooLarge, TypedError
from purelane_web import __version__ as web_version
from purelane_web.analysis import BASELINES, Analysis, Comparison, analyze, compare
from purelane_web.config import WebConfig
from purelane_web.examples import EXAMPLES, Example
from purelane_web.ratelimit import RateLimiter
from purelane_web.scorers import ModelInfo


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    operating_point: str | None = None
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class CompareRequest(AnalyzeRequest):
    baseline: str = "remove_all_directives"


class Baseline(BaseModel):
    id: str
    label: str


class ConfigOut(BaseModel):
    model: str
    model_kind: str
    mode: str
    notice: str | None
    library_version: str
    web_version: str
    operating_points: dict[str, float]
    default_operating_point: str
    threshold: float
    baselines: list[Baseline]
    redteam_enabled: bool
    public: bool
    max_chars: int
    rate_limit: int | None
    counter_url: str | None


def _invalid(field: str, message: str) -> RequestValidationError:
    return RequestValidationError([{"loc": ["body", field], "msg": message, "type": "value_error"}])


def visitor(request: Request, *, trust_proxy: bool) -> str:
    """Who is asking: the last X-Forwarded-For address when a trusted proxy writes it (a
    client can put anything in front of that address, but not after it), else the peer."""
    if trust_proxy:
        last = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
        if last:
            return last
    return request.client.host if request.client else "unknown"


def _configured(sanitizer: Sanitizer, body: AnalyzeRequest, max_chars: int) -> Sanitizer:
    if len(body.text) > max_chars:
        raise PayloadTooLarge(f"at most {max_chars} characters per passage")
    try:
        return sanitizer.configure(operating_point=body.operating_point, threshold=body.threshold)
    except ValueError as exc:
        raise _invalid("operating_point", str(exc)) from exc


def public_router(
    sanitizer: Sanitizer, info: ModelInfo, config: WebConfig, *, redteam_enabled: bool
) -> APIRouter:
    router = APIRouter(prefix="/api")
    cap = config.max_concurrent
    gate = threading.BoundedSemaphore(cap) if cap else None
    limiter = RateLimiter(config.rate_limit) if config.rate_limit else None

    def count(request: Request) -> None:
        if limiter is None:
            return
        wait = limiter.take(visitor(request, trust_proxy=config.trust_proxy))
        if wait is not None:
            raise TypedError(
                429,
                "rate_limited",
                f"at most {limiter.per_minute} checks a minute; try again in {wait} s",
                {"Retry-After": str(wait)},
            )

    @contextmanager
    def slot() -> Generator[None]:
        # Never queue: on a shared CPU a queue only makes every visitor wait longer.
        if gate is None:
            yield
            return
        if not gate.acquire(blocking=False):
            raise TypedError(
                429, "busy", "the demo is busy; try again in a moment", {"Retry-After": "2"}
            )
        try:
            yield
        finally:
            gate.release()

    points: Mapping[str, float] = getattr(sanitizer.scorer, "operating_points", OPERATING_POINTS)

    @router.get("/config")
    def get_config() -> ConfigOut:
        return ConfigOut(
            model=info.model,
            model_kind=info.kind,
            mode=info.mode,
            notice=info.notice,
            library_version=__version__,
            web_version=web_version,
            operating_points=dict(points),
            default_operating_point=DEFAULT_OPERATING_POINT,
            threshold=sanitizer.threshold,
            baselines=[Baseline(id=k, label=v[0]) for k, v in BASELINES.items()],
            redteam_enabled=redteam_enabled,
            public=config.public,
            max_chars=config.max_chars,
            rate_limit=config.rate_limit,
            counter_url=config.counter_url,
        )

    @router.get("/examples")
    def get_examples() -> list[Example]:
        return EXAMPLES

    @router.post("/analyze")
    def post_analyze(body: AnalyzeRequest, request: Request) -> Analysis:
        configured = _configured(sanitizer, body, config.max_chars)
        count(request)
        with slot():
            return analyze(configured, body.text)

    @router.post("/compare")
    def post_compare(body: CompareRequest, request: Request) -> Comparison:
        configured = _configured(sanitizer, body, config.max_chars)
        if body.baseline not in BASELINES:
            raise _invalid("baseline", f"unknown baseline; use one of {sorted(BASELINES)}")
        count(request)
        with slot():
            return compare(body.text, configured, body.baseline)

    return router
