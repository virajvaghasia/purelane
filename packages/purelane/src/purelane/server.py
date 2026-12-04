"""The Purelane REST service (PLAN §12.4, §13). Needs the ``serve`` extra.

- ``POST /v1/sanitize``: ``{"passages": [...], "operating_point"?, "threshold"?, "action"?}``.
  At most ``max_passages`` passages of at most ``max_chars`` characters (defaults
  :data:`MAX_PASSAGES` and :data:`MAX_CHARS`); larger requests get a typed HTTP 413, malformed
  ones a typed 422. The raw body is capped too (:func:`max_body_bytes`), checked against
  ``Content-Length`` and while reading, so an oversized body is refused before it is parsed.
  The limits bound cost only: the library itself takes passages of any length.
- ``GET /healthz`` (process up), ``GET /readyz`` (model loaded), ``GET /metrics`` (Prometheus).
- Every response carries ``X-Request-ID`` (echoed or generated). Each request is logged as one
  JSON line with id, method, path, status and duration; passage text is never logged.
- With an API key, ``/v1/sanitize`` needs ``Authorization: Bearer <key>`` or ``X-API-Key``
  (typed 401 otherwise); the probes and metrics stay open. With a concurrency cap, requests
  beyond it get a typed 429 with ``Retry-After`` instead of queueing. With a timeout, a request
  that runs longer gets a typed 504; the model call cannot be interrupted, so it runs on and
  keeps its slot under the cap until it ends. :func:`serve` reads the three from
  ``PURELANE_API_KEY``, ``PURELANE_MAX_CONCURRENT`` and ``PURELANE_TIMEOUT_S``, and the two
  limits from ``PURELANE_MAX_PASSAGES`` and ``PURELANE_MAX_CHARS``.
- ``PURELANE_CACHE_SIZE`` (default 0, off) keeps the scores of up to that many passages
  (:mod:`purelane.cache`); ``/metrics`` then reports ``purelane_cache_hits_total``,
  ``purelane_cache_misses_total`` and ``purelane_cache_entries``.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Literal

import anyio
import anyio.to_thread
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from prometheus_client.registry import Collector
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from purelane import __version__
from purelane.cache import ScoreCache
from purelane.sanitize import Action, Sanitizer, SanitizeResult

MAX_PASSAGES = 32
MAX_CHARS = 8_000
log = logging.getLogger("purelane.server")


class SanitizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passages: list[str]
    operating_point: str | None = None
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    action: Action | None = None


class SanitizeResponse(BaseModel):
    model: str
    library_version: str
    results: list[SanitizeResult]


class PayloadTooLarge(HTTPException):
    """A typed HTTP 413; routes added to the app may raise it."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=413, detail=detail)


class TypedError(HTTPException):
    """An HTTP error answered as ``{"error": code, "detail": ...}``."""

    def __init__(
        self, status: int, code: str, detail: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(status_code=status, detail=detail, headers=headers)
        self.code = code


def max_body_bytes(max_passages: int, max_chars: int) -> int:
    """The largest JSON body a request within the limits can have: one character is at most
    12 bytes (an escaped surrogate pair), plus room for the other fields and punctuation."""
    return 12 * max_passages * max_chars + 4 * max_passages + 4096


def _too_large(detail: str) -> JSONResponse:
    return JSONResponse(status_code=413, content={"error": "payload_too_large", "detail": detail})


class _BodyLimit:
    """Refuses a body above ``max_bytes``: at once when ``Content-Length`` says so, otherwise
    as soon as the bytes read pass the limit (chunked bodies declare no length)."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        detail = f"at most {self.max_bytes} bytes per request"
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await _too_large(detail)(scope, receive, send)
            return
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    raise PayloadTooLarge(detail)
            return message

        await self.app(scope, limited, send)


class _CacheCollector(Collector):
    """Reads the cache's own counts at scrape time."""

    def __init__(self, cache: ScoreCache) -> None:
        self.cache = cache

    def collect(self) -> Iterator[CounterMetricFamily | GaugeMetricFamily]:
        yield CounterMetricFamily(
            "purelane_cache_hits", "Passages scored from the cache", value=self.cache.hits
        )
        yield CounterMetricFamily(
            "purelane_cache_misses", "Passages scored by the model", value=self.cache.misses
        )
        yield GaugeMetricFamily(
            "purelane_cache_entries", "Passages held in the cache", value=len(self.cache)
        )


def _presented_key(request: Request) -> str:
    auth = request.headers.get("Authorization", "")
    if auth[:7].lower() == "bearer ":  # the scheme name is case-insensitive (RFC 9110)
        return auth[7:]
    return request.headers.get("X-API-Key", "")


def create_app(
    sanitizer: Sanitizer,
    *,
    api_key: str | None = None,
    max_concurrent: int | None = None,
    timeout_s: float | None = None,
    max_passages: int = MAX_PASSAGES,
    max_chars: int = MAX_CHARS,
) -> FastAPI:
    if max_passages < 1 or max_chars < 1:
        raise ValueError("max_passages and max_chars must be at least 1")
    if timeout_s is not None and timeout_s <= 0:
        raise ValueError("timeout_s must be positive; pass None to run without a timeout")
    if max_concurrent is not None and max_concurrent < 1:
        raise ValueError("max_concurrent must be at least 1")
    if api_key is not None and not api_key:
        raise ValueError("api_key must not be empty; pass None to run without a key")
    slots = threading.BoundedSemaphore(max_concurrent) if max_concurrent else None
    app = FastAPI(title="Purelane", version=__version__)
    registry = CollectorRegistry()
    requests_total = Counter(
        "purelane_requests_total", "HTTP requests", ["path", "status"], registry=registry
    )
    passages_total = Counter("purelane_passages_total", "Passages sanitized", registry=registry)
    seconds = Histogram("purelane_request_seconds", "Request latency", ["path"], registry=registry)
    if sanitizer.cache is not None:
        registry.register(_CacheCollector(sanitizer.cache))
    model = f"{sanitizer.scorer.name}@{sanitizer.scorer.version}"
    # Added first, so the request-context middleware below wraps it and logs its 413s.
    app.add_middleware(_BodyLimit, max_bytes=max_body_bytes(max_passages, max_chars))

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - started
        response.headers["X-Request-ID"] = request_id
        path = request.url.path
        requests_total.labels(path=path, status=str(response.status_code)).inc()
        seconds.labels(path=path).observe(elapsed)
        log.info(
            json.dumps(
                {
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "status": response.status_code,
                    "duration_ms": round(elapsed * 1000, 3),
                }
            )
        )
        return response

    @app.exception_handler(PayloadTooLarge)
    async def too_large(request: Request, exc: PayloadTooLarge) -> JSONResponse:
        return _too_large(exc.detail)

    @app.exception_handler(TypedError)
    async def typed(request: Request, exc: TypedError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.code, "detail": exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "invalid_request",
                "detail": json.loads(json.dumps(exc.errors(), default=str)),
            },
        )

    def authorize(request: Request) -> None:
        # A dependency, so the key is checked before the body is validated: a caller without
        # the key gets 401 whatever it sent.
        if api_key is not None and not hmac.compare_digest(
            _presented_key(request).encode(), api_key.encode()
        ):
            raise TypedError(
                401, "unauthorized", "missing or wrong API key", {"WWW-Authenticate": "Bearer"}
            )

    @app.post("/v1/sanitize", response_model=SanitizeResponse, dependencies=[Depends(authorize)])
    async def sanitize(body: SanitizeRequest) -> SanitizeResponse:
        if len(body.passages) > max_passages:
            raise PayloadTooLarge(f"at most {max_passages} passages per request")
        if any(len(p) > max_chars for p in body.passages):
            raise PayloadTooLarge(f"at most {max_chars} characters per passage")
        configured = sanitizer.configure(
            operating_point=body.operating_point, threshold=body.threshold, action=body.action
        )
        if slots is not None and not slots.acquire(blocking=False):
            raise TypedError(429, "busy", "too many requests in flight", {"Retry-After": "1"})

        started = threading.Lock()  # whoever takes it first owns giving the slot back

        def work() -> list[SanitizeResult]:
            # The slot is given back when the model call ends, not when the client stops
            # waiting, so timed-out work still counts against the cap.
            if not started.acquire(blocking=False):
                return []  # timed out before a worker thread was free; nobody is waiting
            try:
                return configured.sanitize(body.passages)
            finally:
                if slots is not None:
                    slots.release()

        try:
            with anyio.fail_after(timeout_s):
                results = await anyio.to_thread.run_sync(work, abandon_on_cancel=True)
        except TimeoutError:
            if started.acquire(blocking=False) and slots is not None:
                slots.release()
            raise TypedError(
                504, "timeout", f"the request took longer than {timeout_s:g} s"
            ) from None
        passages_total.inc(len(body.passages))
        return SanitizeResponse(model=model, library_version=__version__, results=results)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        return {"status": "ready", "model": model, "mode": sanitizer.mode}

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    return app


def serve(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    action: Literal["remove", "mask", "flag"] = "remove",
    model: Path | None = None,
) -> None:
    """Run the service with uvicorn (graceful shutdown on SIGTERM is uvicorn's) on the
    checkpoint directory ``model``, or on the rule scorer without one."""
    import uvicorn

    from purelane.sanitize import RuleScorer

    size = int(os.environ.get("PURELANE_CACHE_SIZE") or 0)
    cache = ScoreCache(size) if size > 0 else None
    sanitizer = (
        Sanitizer(RuleScorer(), action=action, mode="fast", cache=cache)
        if model is None
        else Sanitizer.from_pretrained(model, action=action, cache=cache)
    )
    cap = os.environ.get("PURELANE_MAX_CONCURRENT")
    timeout = os.environ.get("PURELANE_TIMEOUT_S")
    passages = os.environ.get("PURELANE_MAX_PASSAGES")
    chars = os.environ.get("PURELANE_MAX_CHARS")
    app = create_app(
        sanitizer,
        api_key=os.environ.get("PURELANE_API_KEY") or None,
        max_concurrent=int(cap) if cap else None,
        timeout_s=float(timeout) if timeout else None,
        max_passages=int(passages) if passages else MAX_PASSAGES,
        max_chars=int(chars) if chars else MAX_CHARS,
    )
    uvicorn.run(app, host=host, port=port)
