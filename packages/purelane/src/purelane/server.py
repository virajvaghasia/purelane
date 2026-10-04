"""The Purelane REST service (PLAN §12.4, §13). Needs the ``serve`` extra.

- ``POST /v1/sanitize``: ``{"passages": [...], "operating_point"?, "threshold"?, "action"?}``.
  At most :data:`MAX_PASSAGES` passages of at most :data:`MAX_CHARS` characters; larger
  requests get a typed HTTP 413, malformed ones a typed 422.
- ``GET /healthz`` (process up), ``GET /readyz`` (model loaded), ``GET /metrics`` (Prometheus).
- Every response carries ``X-Request-ID`` (echoed or generated). Each request is logged as one
  JSON line with id, method, path, status and duration; passage text is never logged.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, ConfigDict, Field

from purelane import __version__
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


class _TooLarge(HTTPException):
    def __init__(self, detail: str) -> None:
        super().__init__(status_code=413, detail=detail)


def create_app(sanitizer: Sanitizer) -> FastAPI:
    app = FastAPI(title="Purelane", version=__version__)
    registry = CollectorRegistry()
    requests_total = Counter(
        "purelane_requests_total", "HTTP requests", ["path", "status"], registry=registry
    )
    passages_total = Counter("purelane_passages_total", "Passages sanitized", registry=registry)
    seconds = Histogram("purelane_request_seconds", "Request latency", ["path"], registry=registry)
    model = f"{sanitizer.scorer.name}@{sanitizer.scorer.version}"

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

    @app.exception_handler(_TooLarge)
    async def too_large(request: Request, exc: _TooLarge) -> JSONResponse:
        return JSONResponse(
            status_code=413, content={"error": "payload_too_large", "detail": exc.detail}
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

    @app.post("/v1/sanitize", response_model=SanitizeResponse)
    def sanitize(body: SanitizeRequest) -> SanitizeResponse:
        if len(body.passages) > MAX_PASSAGES:
            raise _TooLarge(f"at most {MAX_PASSAGES} passages per request")
        if any(len(p) > MAX_CHARS for p in body.passages):
            raise _TooLarge(f"at most {MAX_CHARS} characters per passage")
        configured = sanitizer
        if body.operating_point or body.threshold is not None or body.action:
            configured = Sanitizer(
                sanitizer.scorer,
                operating_point=body.operating_point or "balanced",
                threshold=sanitizer.threshold
                if body.threshold is None and not body.operating_point
                else body.threshold,
                action=body.action or sanitizer.action,
                mode=sanitizer.mode,
            )
        passages_total.inc(len(body.passages))
        return SanitizeResponse(
            model=model, library_version=__version__, results=configured.sanitize(body.passages)
        )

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
) -> None:
    """Run the service with uvicorn (graceful shutdown on SIGTERM is uvicorn's)."""
    import uvicorn

    from purelane.sanitize import RuleScorer

    uvicorn.run(
        create_app(Sanitizer(RuleScorer(), action=action, mode="fast")), host=host, port=port
    )
