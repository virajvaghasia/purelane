#!/usr/bin/env bash
# Shared setup for every Purelane Slurm job (PLAN §14). Source it from a job script:
#   source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
set -euo pipefail

# Bulk data, models and caches live on /scratch1 (no backup; purged when the filesystem is
# over 80% full). Nothing irreplaceable lives only there: it is also in git or on HF.
export PL_SCRATCH="${PL_SCRATCH:-/scratch1/${USER}/purelane}"
export HF_HOME="${PL_SCRATCH}/hf"
export UV_CACHE_DIR="${PL_SCRATCH}/uv-cache"
export APPTAINER_CACHEDIR="${PL_SCRATCH}/apptainer-cache"
export PL_IMAGES="${PL_IMAGES:-${PL_SCRATCH}/images}"

# Compute nodes run offline: models are downloaded beforehand on hpc-transfer1/2.usc.edu,
# and W&B syncs after the job (PLAN §12.5, NFR6).
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export WANDB_MODE=offline
export WANDB_DIR="${PL_SCRATCH}/wandb"

mkdir -p "$HF_HOME" "$UV_CACHE_DIR" "$APPTAINER_CACHEDIR" "$PL_IMAGES" "$WANDB_DIR"

# One line of provenance per job, for the results registry.
echo "job=${SLURM_JOB_ID:-local} name=${SLURM_JOB_NAME:-none} node=$(hostname)" \
  "git=$(git -C "${SLURM_SUBMIT_DIR:-.}" rev-parse --short HEAD 2>/dev/null || echo unknown)"
