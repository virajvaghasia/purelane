#!/usr/bin/env bash
# Mutation testing of the core modules (PLAN §12.2: at least 70% of mutants killed).
#
# mutmut names a mutant by its path below one source directory, and this workspace has two
# (packages/*/src), so the tests would never be matched to the mutants. This script builds a
# flat copy (src/purelane, src/purelane_bench, tests, tools, infra, data/manifests), runs mutmut
# there and writes the result to dist/mutation/:
#   stats.json      counts per outcome (mutmut export-cicd-stats)
#   survivors.txt   every mutant that was not killed
#   survivors.diff  the change each survivor made
# The modules are the ones in tools/core-modules.txt; the tests are the unit, property and
# contract suites without the integration tests. The score is caught mutants over all mutants;
# the script exits 1 below PL_MUTATE_MIN (default 70).
#
#   tools/mutate.sh                          # everything; hours on a laptop, so use the cluster
#   PL_MUTATE_ONLY='src/purelane/segment.py' PL_MUTATE_TESTS=tests/unit/test_segment.py tools/mutate.sh
#
# PL_MUTATE_JOBS caps the parallel workers (default: every core mutmut sees; set it under
# Slurm, where that is the whole node). PL_MUTMUT is the command that runs mutmut (default: uv with the pinned version). It must be
# the console script, not `python -m mutmut`: run as a module, mutmut is loaded twice and the
# copy the mutants report to is not the one that reads the report.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out="${PL_MUTATE_OUT:-$root/dist/mutation}"
work="${PL_MUTATE_WORK:-$out/work}"
minimum="${PL_MUTATE_MIN:-70}"
read -r -a mutmut <<< "${PL_MUTMUT:-uv run --project $root --with mutmut==3.8.1 mutmut}"
read -r -a tests <<< "${PL_MUTATE_TESTS:-tests/unit tests/property tests/contract}"

rm -rf "$work"
mkdir -p "$work/src" "$work/data"
cp -R "$root/packages/purelane/src/purelane" "$root/packages/purelane-bench/src/purelane_bench" \
  "$work/src/"
cp -R "$root/tests" "$root/tools" "$root/infra" "$root/.github" "$work/"
cp -R "$root/data/manifests" "$work/data/"
find "$work" -name __pycache__ -prune -exec rm -rf {} +

if [[ -n "${PL_MUTATE_ONLY:-}" ]]; then
  read -r -a only <<< "$PL_MUTATE_ONLY"
else
  only=()
  while IFS= read -r pattern; do
    only+=("src/${pattern#\*/}")
  done < <(grep -v -e '^#' -e '^$' "$root/tools/core-modules.txt")
fi

quoted() { # a TOML array of the arguments
  local sep="" item
  printf '['
  for item in "$@"; do
    printf '%s"%s"' "$sep" "$item"
    sep=", "
  done
  printf ']'
}

{
  cat "$root/pyproject.toml"
  printf '\n[tool.mutmut]\nsource_paths = ["src"]\n'
  printf 'only_mutate = %s\n' "$(quoted "${only[@]}")"
  printf 'pytest_add_cli_args_test_selection = %s\n' "$(quoted "${tests[@]}" -m "not integration")"
  # Two tests check the repository itself (git-tracked files, the packages/ layout), which
  # the flat copy does not have.
  printf 'pytest_add_cli_args = ["-p", "no:cacheprovider", "--no-cov", '
  printf '"--ignore=tests/unit/test_source_hygiene.py", '
  printf '"--ignore=tests/unit/test_license_files.py"]\n'
  printf 'also_copy = ["tests", "tools", "data", "infra", ".github"]\n'
} > "$work/pyproject.toml"

cd "$work"
# The mutated copy comes first on the path, before the installed packages. The directory must
# exist when Python starts: a path entry that is missing at the first import is never looked
# at again.
mkdir -p "$work/mutants/src"
export PYTHONPATH="$work/mutants/src${PYTHONPATH:+:$PYTHONPATH}"
jobs=()
[[ -z "${PL_MUTATE_JOBS:-}" ]] || jobs=(--max-children "$PL_MUTATE_JOBS")
"${mutmut[@]}" run "${jobs[@]}" < /dev/null | tr '\r' '\n' | grep -v -e 'Generating mutants' -e 'Running stats' -e '^$' | tail -n 40
"${mutmut[@]}" export-cicd-stats > /dev/null
cp mutants/mutmut-cicd-stats.json "$out/stats.json"
"${mutmut[@]}" results > "$out/survivors.txt" || true
# The work directory is often temporary, so keep each survivor's diff for triage later.
: > "$out/survivors.diff"
while IFS= read -r name; do
  "${mutmut[@]}" show "$name" >> "$out/survivors.diff" 2>&1 || true
done < <(sed -n 's/^ *\([^: ]*\): survived$/\1/p' "$out/survivors.txt")

python3 - "$out/stats.json" "$minimum" << 'PY'
import json
import sys

stats = json.load(open(sys.argv[1]))
minimum = float(sys.argv[2])
# A mutant no test reaches counts as not caught; a timeout counts as caught (the suite failed).
mutants = stats["total"] - stats["skipped"]
caught = stats["killed"] + stats["timeout"]
score = 100 * caught / mutants if mutants else 0.0
print(json.dumps(stats))
print(f"mutation score: {score:.1f}% ({caught} of {mutants} mutants caught; "
      f"{stats['survived']} survived, {stats['no_tests']} reached by no test)")
sys.exit(0 if score >= minimum else 1)
PY
