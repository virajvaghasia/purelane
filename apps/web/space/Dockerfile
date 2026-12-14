# The Purelane demo as a Hugging Face Space (PLAN §13, ADR-0013). Not built from this folder:
# tools/space/assemble.sh copies this file to the root of a Space build context that holds
# only the purelane library, the web app and the lock (no benchmark or attack code).
# Three stages: node builds the frontend, uv builds the Python environment, and the runtime
# image gets only those two. Bases pinned by digest (ADR-0003). The model is not in the image:
# start.py downloads one pinned revision of the (private until release) model repo at start.
FROM node@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS ui
WORKDIR /app/apps/web/ui
COPY apps/web/ui/package.json apps/web/ui/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY apps/web/ui ./
RUN npm run build

FROM python@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535 AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
RUN pip install --no-cache-dir "uv==0.11.28"
COPY pyproject.toml uv.lock .python-version ./
COPY packages ./packages
COPY apps/web/pyproject.toml apps/web/README.md ./apps/web/
COPY apps/web/src ./apps/web/src
COPY --from=ui /app/apps/web/src/purelane_web/dist ./apps/web/src/purelane_web/dist
RUN uv sync --locked --no-dev --no-editable --package purelane-web --extra onnx

FROM python@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535
# onnxruntime's telemetry (on by default since 1.29) is off. The Hub stays online only for
# start.py's one pinned download; start.py turns it off for the app.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ORT_DISABLE_TELEMETRY=1 \
    HF_HUB_DISABLE_TELEMETRY=1 PATH=/app/.venv/bin:$PATH \
    PURELANE_WEB_PUBLIC=1 PURELANE_WEB_MAX_CONCURRENT=2 PURELANE_WEB_CACHE_SIZE=2048 \
    PURELANE_WEB_FRAME_ANCESTORS="https://huggingface.co https://*.hf.space"
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && pip uninstall -y pip setuptools wheel \
    && useradd --create-home --uid 1000 user
COPY --from=build /app/.venv /app/.venv
COPY --chmod=0444 start.py /app/start.py
USER user
WORKDIR /home/user
EXPOSE 7860
CMD ["python", "/app/start.py"]
