"""The web app: the Purelane service (``purelane.server.create_app``) plus the ``/api`` routes and
the built frontend. Unknown non-API paths serve ``index.html`` so the frontend's own routes
work on reload; files are only ever served from inside the static directory.

The public build (``PURELANE_WEB_PUBLIC``) serves only what the frontend uses: the service's
batch endpoint ``/v1/sanitize`` (no demo limits), ``/metrics`` and the generated API docs are
closed with a 404; ``/healthz`` and ``/readyz`` stay for the container's checks."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from purelane.server import create_app
from purelane_web.api import public_router
from purelane_web.config import WebConfig
from purelane_web.scorers import load_sanitizer

STATIC_DIR = Path(__file__).parent / "dist"


def security_headers_for(
    frame_ancestors: str = "'none'", counter_url: str | None = None
) -> dict[str, str]:
    connect = f"'self' {counter_url}" if counter_url else "'self'"
    return {
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            f"font-src 'self'; connect-src {connect}; frame-ancestors {frame_ancestors}; "
            "base-uri 'self'; form-action 'self'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }


SECURITY_HEADERS = security_headers_for()
_API_PREFIXES = ("api/", "v1/")
# Closed in the public build (paths without the leading slash).
PUBLIC_CLOSED = frozenset(
    {"v1/sanitize", "metrics", "openapi.json", "docs", "docs/oauth2-redirect", "redoc"}
)


def build_app(config: WebConfig, *, static_dir: Path | None = STATIC_DIR) -> FastAPI:
    sanitizer, info = load_sanitizer(config)
    app = create_app(sanitizer)
    app.title = "Purelane web"
    # /readyz names the model the way the pages do (ModelInfo.model): the service's own
    # label ends in the base model's revision, which reads like a commit that does not exist.
    app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/readyz"]

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        return {"status": "ready", "model": info.model, "mode": sanitizer.mode}

    app.include_router(public_router(sanitizer, info, config, redteam_enabled=config.redteam))
    headers = security_headers_for(config.frame_ancestors, config.counter_url)
    if config.redteam:
        try:
            from purelane_bench.redteam.session import RedTeamStore
            from purelane_web.redteam_api import redteam_router
        except ImportError as exc:  # pragma: no cover  # the redteam extra is missing
            raise RuntimeError("red-team mode needs: uv sync --extra redteam") from exc
        store = RedTeamStore(config.data_dir / "redteam", seed=config.redteam_seed)
        app.include_router(redteam_router(sanitizer, store))

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if config.public and request.url.path.strip("/") in PUBLIC_CLOSED:
            # A 404 for every method, before any route (or the frontend's fallback) sees it.
            response: Response = JSONResponse(status_code=404, content={"detail": "Not Found"})
        else:
            response = await call_next(request)
        response.headers.update(headers)
        return response

    if static_dir is not None and (static_dir / "index.html").is_file():
        root = static_dir.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def frontend(path: str) -> FileResponse:
            if path.startswith(_API_PREFIXES):
                raise HTTPException(status_code=404, detail="not found")
            candidate = (root / path).resolve()
            if path and candidate.is_relative_to(root) and candidate.is_file():
                if path.startswith("assets/"):
                    # Hashed file names: a new build gets new names, so these never go stale.
                    return FileResponse(
                        candidate, headers={"Cache-Control": "public, max-age=31536000, immutable"}
                    )
                return FileResponse(candidate, headers={"Cache-Control": "no-cache"})
            # The page names the current build's assets: always revalidate it, or a browser
            # keeps an old page whose style and script files no longer exist (unstyled text).
            return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app
