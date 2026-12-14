#!/usr/bin/env bash
# Assemble the build context of the Purelane demo Space into OUT_DIR, from COMMITTED files
# only (git archive of one commit): the purelane library, the web app, the lock, and the
# metadata uv needs to resolve the workspace. No benchmark or attack code goes in.
# Usage: tools/space/assemble.sh OUT_DIR [COMMIT]   (COMMIT defaults to HEAD)
set -euo pipefail

out=${1:?usage: assemble.sh OUT_DIR [COMMIT]}
commit=$(git rev-parse --verify "${2:-HEAD}^{commit}")
root=$(git rev-parse --show-toplevel)

if [[ -e "$out" && -n "$(ls -A "$out")" ]]; then
  echo "assemble: $out is not empty" >&2
  exit 2
fi
mkdir -p "$out"

git -C "$root" archive "$commit" \
  pyproject.toml uv.lock .python-version LICENSE NOTICE \
  packages/purelane \
  packages/purelane-bench/pyproject.toml packages/purelane-bench/README.md \
  apps/web/pyproject.toml apps/web/README.md apps/web/src apps/web/ui \
  | tar -x -C "$out"

# The Space's own files sit at the root of its repo.
for f in Dockerfile start.py README.md; do
  git -C "$root" show "$commit:apps/web/space/$f" > "$out/$f"
done
printf '%s\n' "$commit" > "$out/SOURCE_COMMIT"

# Nothing from the benchmark side may ride along.
if find "$out" -path '*purelane_bench*' -print -quit | grep -q .; then
  echo "assemble: benchmark code found in $out" >&2
  exit 1
fi
echo "assemble: $out from $commit"
