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

# Compute nodes have no internet: models are downloaded beforehand on hpc-transfer1.usc.edu,
# and W&B syncs after the job (PLAN §12.5, NFR6).
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export WANDB_MODE=offline
export WANDB_DIR="${PL_SCRATCH}/wandb"

mkdir -p "$HF_HOME" "$UV_CACHE_DIR" "$APPTAINER_CACHEDIR" "$PL_IMAGES" "$WANDB_DIR"

# Apptainer is a module on Discovery, and only /home1 and /tmp are mounted automatically, so
# scratch and the project directory are bound explicitly (docs/carc_reference.md).
module load apptainer
export APPTAINER_BIND="/scratch1/${USER},/project2/<account>"

# One line of provenance per job, for the results registry.
echo "job=${SLURM_JOB_ID:-local} name=${SLURM_JOB_NAME:-none} node=$(hostname)" \
  "git=$(git -C "${SLURM_SUBMIT_DIR:-.}" rev-parse --short HEAD 2>/dev/null || echo unknown)"

# Core images (core.sif, core-gpu.sif) install our packages editable under /opt/purelane, so a
# job binds the submitting checkout's packages over them and runs exactly the commit logged
# above; only dependencies come from the image. A uv.lock that differs from the image's means
# the dependencies changed: rebuild the image first.
# shellcheck disable=SC2034  # read by the job scripts that source this file
core_bind=(--bind "${SLURM_SUBMIT_DIR:-.}/packages:/opt/purelane/packages:ro")
check_core_image() {
  if ! apptainer exec "$1" cat /opt/purelane/uv.lock | cmp -s - "${SLURM_SUBMIT_DIR:-.}/uv.lock"; then
    echo "uv.lock differs from the one in $1: rebuild the image" >&2
    exit 1
  fi
}
