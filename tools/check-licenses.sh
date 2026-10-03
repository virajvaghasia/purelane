#!/usr/bin/env bash
# Fail if any installed dependency uses a license outside tools/license-allowlist.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
allow="$(grep -v '^#' tools/license-allowlist.txt | grep -v '^$' | paste -sd ';' -)"
uv run --locked pip-licenses --partial-match --allow-only="$allow" --format=markdown
