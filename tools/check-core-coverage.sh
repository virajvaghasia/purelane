#!/usr/bin/env bash
# Hold the core modules in tools/core-modules.txt to >= 90% coverage (line + branch).
# Run after pytest has written .coverage.
set -euo pipefail
cd "$(dirname "$0")/.."
include="$(grep -v '^#' tools/core-modules.txt | grep -v '^$' | paste -sd ',' - || true)"
if [[ -z "$include" ]]; then
  echo "no core modules listed yet; skipping the 90% core-module gate"
  exit 0
fi
uv run --locked coverage report --include="$include" --fail-under=90
