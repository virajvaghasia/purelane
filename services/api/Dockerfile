# Purelane REST service, CPU image (PLAN §13). Build from the repository root:
#   docker build -f services/api/Dockerfile -t purelane-api:dev .
# Base pinned by digest (python:3.11-slim, ADR-0003). Runs as a non-root user.
# Without a model it serves the rule baseline. To serve an exported checkpoint (model.onnx,
# no torch in the image), mount its directory and name it:
#   docker run -p 8000:8000 -v "$PWD/ckpt/onnx/aug0:/model:ro" -e PURELANE_MODEL=/model purelane-api:dev
FROM python@sha256:bab1b7ef4b450c81002278d035eff85ebe394ae94df904f7a3ba14f7e16e487b

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
WORKDIR /app
RUN pip install --no-cache-dir "uv==0.11.28"
COPY pyproject.toml uv.lock .python-version ./
COPY packages ./packages
# uv reads every workspace member to resolve the lock; the service needs only its metadata.
COPY apps/web/pyproject.toml apps/web/README.md ./apps/web/
RUN uv sync --locked --no-dev --package purelane --extra serve --extra onnx \
    && useradd --create-home --uid 10001 purelane
USER purelane
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"
CMD ["/app/.venv/bin/purelane", "serve", "--host", "0.0.0.0", "--port", "8000"]
