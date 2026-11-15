# Purelane REST service, CPU image (PLAN §13). Build from the repository root:
#   docker build -f services/api/Dockerfile -t purelane-api:dev .
# Base pinned by digest (python:3.11-slim, ADR-0003). Two stages: uv builds the environment,
# and the runtime image gets only that environment (no uv, pip, setuptools or caches).
# Runs as a non-root user.
# Without a model it serves the rule baseline. To serve an exported checkpoint (model.onnx,
# no torch in the image), mount its directory and name it:
#   docker run -p 8000:8000 -v "$PWD/ckpt/onnx/aug0:/model:ro" -e PURELANE_MODEL=/model purelane-api:dev
FROM python@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535 AS build

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
RUN pip install --no-cache-dir "uv==0.11.28"
COPY pyproject.toml uv.lock .python-version ./
COPY packages ./packages
# uv reads every workspace member to resolve the lock; the service needs only its metadata.
COPY apps/web/pyproject.toml apps/web/README.md ./apps/web/
RUN uv sync --locked --no-dev --no-editable --package purelane --extra serve --extra onnx

FROM python@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535

# No outbound calls: the Hub is offline and onnxruntime's telemetry (on by default since 1.29)
# is off.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    ORT_DISABLE_TELEMETRY=1
# Debian security updates since the base was built; the service installs nothing at run time.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
    && pip uninstall -y pip setuptools wheel \
    && useradd --create-home --uid 10001 purelane
COPY --from=build /app/.venv /app/.venv
USER purelane
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["/app/.venv/bin/purelane", "serve", "--host", "0.0.0.0", "--port", "8000"]
