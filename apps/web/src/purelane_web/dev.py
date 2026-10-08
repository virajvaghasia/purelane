"""``uvicorn --factory purelane_web.dev:app``: the app for ``just web-dev``, settings from the
environment, red-team routes on and no static files (Vite serves the frontend)."""

from __future__ import annotations

import os
from dataclasses import replace

from fastapi import FastAPI

from purelane_web.app import build_app
from purelane_web.config import WebConfig


def app() -> FastAPI:
    config = replace(WebConfig.from_env(os.environ), redteam=True)
    return build_app(config, static_dir=None)
