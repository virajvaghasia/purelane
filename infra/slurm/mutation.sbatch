#!/usr/bin/env bash
# Mutation testing of the core modules on a CARC CPU node (PLAN §12.2, tools/mutate.sh):
# core.sif with the checkout's packages bound, the pinned test packages from $PL_TESTDEPS and
# mutmut from $PL_MUTDEPS. The result goes to $PL_SCRATCH/runs/mutation/<job>/ (stats.json,
# survivors.txt); the job fails below PL_MUTATE_MIN (default 70).
#
#   sbatch --account="$PL_ACCOUNT" infra/slurm/mutation.sbatch
#
# One-time setup of $PL_MUTDEPS on a login node (pip 23 or newer; the system pip is older, so
# use a venv's):
#   python -m pip install --target "$PL_MUTDEPS" --only-binary=:all: --python-version 3.11 \
#     --implementation cp --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 \
#     mutmut==3.8.1
#SBATCH --job-name=pl-mutation
#SBATCH --partition=main
#SBATCH --cpus-per-task=16
#SBATCH --mem=32G
#SBATCH --time=08:00:00
#SBATCH --output=pl-mutation-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_TESTDEPS:=${PL_SCRATCH}/testdeps}"
: "${PL_MUTDEPS:=${PL_SCRATCH}/mutdeps}"
: "${PL_PURPOSE:=mutation testing of the core modules}"
cd "$SLURM_SUBMIT_DIR"
image="$PL_IMAGES/${PL_CORE_IMAGE:-core.sif}"
check_core_image "$image"
out="$PL_SCRATCH/runs/mutation/$SLURM_JOB_ID"
work="${SLURM_TMPDIR:-/tmp}/pl-mutation-$SLURM_JOB_ID"
mkdir -p "$out"
pl_report() { cat "$out/stats.json" 2> /dev/null || echo "no stats.json in $out"; }
trap 'rm -rf "$work"; pl_notify' EXIT
apptainer exec --cleanenv "${core_bind[@]}" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  --env "PYTHONPATH=$PL_TESTDEPS:$PL_MUTDEPS:$SLURM_SUBMIT_DIR/apps/web/src" \
  --env "PL_MUTATE_OUT=$out" --env "PL_MUTATE_WORK=$work" \
  --env "PL_MUTATE_JOBS=${SLURM_CPUS_PER_TASK:-8}" --env "PL_MUTATE_MIN=${PL_MUTATE_MIN:-70}" \
  --env "PL_MUTATE_ONLY=${PL_MUTATE_ONLY:-}" --env "PL_MUTATE_TESTS=${PL_MUTATE_TESTS:-}" \
  --env "PL_MUTMUT=python $PL_MUTDEPS/bin/mutmut" "$image" bash tools/mutate.sh
