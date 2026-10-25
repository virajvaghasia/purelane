#!/usr/bin/env bash
# The repository test suite on a CARC CPU node (ADR-0022): core.sif, with the checkout's packages
# bound over the image's, the web app from the checkout and the pinned test packages from
# $PL_TESTDEPS. Integration tests (tiny models) are left out; the invisible-character check needs
# git, which the image lacks, and runs in the pre-commit hook instead.
#
#   sbatch --account="$PL_ACCOUNT" infra/slurm/tests.sbatch
#
# PL_TEST_MARKS=integration runs the integration tests instead (tiny models on CPU, read from
# $HF_HOME offline, so download_model.sh them first); coverage gates apply to the default run
# only.
#
# One-time setup of $PL_TESTDEPS on a login node (versions from uv.lock's dev group):
#   uv export --locked --group dev --no-hashes --no-emit-workspace --format requirements-txt \
#     | grep -E '^(pytest|pytest-cov|coverage|hypothesis|sortedcontainers|iniconfig|pluggy|syrupy)==' \
#     > req-test.txt   # on a machine with uv; copy the file to CARC
#   python3 -m pip install --target "$PL_TESTDEPS" --no-deps --only-binary=:all: \
#     --python-version 3.11 --implementation cp --platform manylinux2014_x86_64 -r req-test.txt
#SBATCH --job-name=pl-tests
#SBATCH --partition=main
#SBATCH --cpus-per-task=8
#SBATCH --mem=24G
#SBATCH --time=01:00:00
#SBATCH --output=pl-tests-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_TESTDEPS:=${PL_SCRATCH}/testdeps}"
cd "$SLURM_SUBMIT_DIR"
core_modules="$(grep -v '^#' tools/core-modules.txt | grep -v '^$' | paste -sd ',' - || true)"
image="$PL_IMAGES/${PL_CORE_IMAGE:-core.sif}"
check_core_image "$image"
if [[ "${PL_TEST_MARKS:-}" == integration ]]; then
  apptainer exec --cleanenv "${core_bind[@]}" --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 \
    --env TRANSFORMERS_OFFLINE=1 --env "PYTHONPATH=$PL_TESTDEPS:$SLURM_SUBMIT_DIR/apps/web/src" "$image" \
    python -m pytest -q -p no:cacheprovider --no-cov -m integration tests/integration
  exit
fi
apptainer exec --cleanenv "${core_bind[@]}" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  --env "PYTHONPATH=$PL_TESTDEPS:$SLURM_SUBMIT_DIR/apps/web/src" \
  --env "COVERAGE_FILE=/tmp/pl-coverage-$SLURM_JOB_ID" "$image" bash -ec "
    python -m pytest -q -p no:cacheprovider -m 'not integration' \
      --deselect tests/unit/test_source_hygiene.py::test_no_invisible_characters_in_tracked_files \
      --cov --cov-report=term:skip-covered
    python -m coverage report --include='$core_modules' --fail-under=90"
