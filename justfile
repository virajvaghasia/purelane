# Task runner (PLAN §12.1). From a fresh clone: `just setup && just test`.

set shell := ["bash", "-euo", "pipefail", "-c"]

# List the recipes
default:
    @just --list

# Install the locked environment and the git hooks
setup:
    uv sync --locked
    uv run --locked pre-commit install

# Lint and check formatting
lint:
    uv run --locked ruff check .
    uv run --locked ruff format --check .

# Apply lint fixes and formatting
fmt:
    uv run --locked ruff check --fix .
    uv run --locked ruff format .

# Lint shell scripts (tools/ and the Slurm templates)
shellcheck:
    uvx --from shellcheck-py==0.11.0.1 shellcheck -s bash -x tools/*.sh infra/slurm/*.sh infra/slurm/*.sbatch

# Re-export infra/envs/core.lock from uv.lock (CI fails if it is stale)
lock-core:
    uv export --locked --no-dev --no-emit-workspace --format requirements.txt -o infra/envs/core.lock -q

# Type-check (strict on packages/*/src and tools/)
typecheck:
    uv run --locked pyright

# Full test suite with the coverage gates (85% overall, 90% on core modules)
test:
    uv run --locked pytest --cov --cov-report=term --cov-report=xml
    tools/check-core-coverage.sh

# Tiny-model integration tests (needs the model extra: uv sync --all-packages --all-extras)
test-integration:
    uv run pytest -q -m integration tests/integration --cov=purelane.model --cov=purelane.onnx --cov=purelane_bench.train --cov-config=/dev/null --cov-branch --cov-report=term-missing

# Quick loop: stop at the first failure, skip slow and integration tests
test-fast:
    uv run --locked pytest -x -q -m "not slow and not integration"

# NFR4: the 10k-case fuzz run of the sanitizer and the service (same corpus every time)
fuzz:
    PURELANE_FUZZ_CASES=10000 uv run --locked pytest -q --no-cov --hypothesis-show-statistics tests/property/test_sanitizer_fuzz.py

# Mutation testing of the core modules (PLAN §12.2). Hours of CPU: on the cluster it is
# infra/slurm/mutation.sbatch; here, pass one module and its tests through PL_MUTATE_ONLY and
# PL_MUTATE_TESTS (see tools/mutate.sh).
mutate:
    tools/mutate.sh

# Build the docs site exactly as CI does
docs:
    uv run --locked mkdocs build --strict

# Serve the docs locally with live reload
docs-serve:
    uv run --locked mkdocs serve

# Build sdists and wheels for both packages into dist/
build:
    uv build --all-packages --out-dir dist

# Dependency CVEs, static security checks and the license allowlist
audit:
    uv run --locked pip-audit --skip-editable --progress-spinner off --ignore-vuln PYSEC-2026-4403 --ignore-vuln PYSEC-2026-4404 --ignore-vuln PYSEC-2026-4405 --ignore-vuln PYSEC-2026-4406 --ignore-vuln CVE-2026-137940
    uv run --locked bandit -q -r packages/purelane/src packages/purelane-bench/src tools apps
    tools/check-licenses.sh

# CycloneDX SBOM of what the service image installs (serve + onnx extras), from uv.lock
sbom:
    mkdir -p dist
    uv export --locked --no-dev --no-emit-workspace --package purelane --extra serve --extra onnx --format requirements.txt -q -o dist/service-requirements.txt
    uvx --from cyclonedx-bom==8.0.1 cyclonedx-py requirements dist/service-requirements.txt --of JSON -o dist/purelane-service.cdx.json

# Build the service image and scan it for known vulnerabilities that have a fix (needs Docker);
# fails on High or Critical. The image is scanned from a tar file, not through the Docker socket.
scan:
    mkdir -p dist
    docker build -q -f services/api/Dockerfile -t purelane-api:scan .
    docker save purelane-api:scan -o dist/purelane-api.tar
    trap 'rm -f dist/purelane-api.tar' EXIT; docker run --rm -v "$PWD/dist:/scan:ro" anchore/grype@sha256:13113eeceab017260370cf540e1d25442c59665fd07d1b09b66d63bb0c282887 docker-archive:/scan/purelane-api.tar --only-fixed --fail-on high

# Scan the git history for secrets (needs a local gitleaks binary)
secrets:
    gitleaks git --redact --no-banner .

# Check a commit message file the way the commit-msg hook does
commit-msg FILE:
    uv run --locked python tools/check_commit_msg.py {{FILE}}

# Everything CI runs, in CI order
check: lint shellcheck typecheck test docs build audit

# End-to-end run of the whole pipeline on a fixture benchmark, with mock generator and judge
bench-mini:
    uv run --locked pytest -q tests/e2e

# The web app (ADR-0013) on http://127.0.0.1:8765, with the red-team routes; builds the UI first
web *args:
    cd apps/web/ui && npm ci --no-fund --no-audit && npm run build
    uv run --locked purelane-web --redteam --open {{args}}

# Web UI development: the API on :8765 with reload, and Vite with hot reload on :5173
web-dev:
    uv run --locked uvicorn --factory purelane_web.dev:app --port 8765 --reload & cd apps/web/ui && npm run dev

# Screenshots of the app's key states into docs/design/screens (the app must be running)
web-shots out="docs/design/screens":
    cd apps/web/ui && node scripts/shots.mjs ../../../{{out}}

# A visible, step-by-step tour of the app (the app must be running with --redteam)
web-tour out="runs/web-tour":
    cd apps/web/ui && node scripts/walkthrough.mjs ../../../{{out}}
