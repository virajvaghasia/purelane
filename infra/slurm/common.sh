#!/usr/bin/env bash
# Shared setup for every Purelane Slurm job (PLAN §14). Source it from a job script:
#   source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
set -euo pipefail

# A detailed email when the job ends, to PL_MAIL (sent by notify.py through CARC's relay):
# what it was for (PL_PURPOSE), how it went, what it produced (the job script's pl_report, if it
# defines one), the log's last lines on a failure, and what comes next (PL_NEXT). Installed
# first, so a job that fails in this setup still reports. Slurm's own mail is one subject line;
# submit with --mail-type=FAIL,TIME_LIMIT as the backup for a job killed before this can run.
pl_notify() {
  local code=$?
  set +e
  [[ -n "${PL_MAIL:-}" ]] || return 0
  local state="COMPLETED"
  ((code == 0)) || state="FAILED (exit ${code})"
  local purpose="${PL_PURPOSE:-${SLURM_JOB_NAME:-a Purelane job}}"
  local log
  log="$(scontrol show job "${SLURM_JOB_ID:-0}" 2>/dev/null | sed -n 's/^ *StdOut=//p')"
  {
    echo "What it was for: ${purpose}"
    echo "Result: ${state} after $((SECONDS / 60)) min $((SECONDS % 60)) s"
    echo "Job ${SLURM_JOB_ID:-local} (${SLURM_JOB_NAME:-none}) on $(hostname)," \
      "code at git $(git -C "${SLURM_SUBMIT_DIR:-.}" rev-parse --short HEAD 2>/dev/null || echo unknown)"
    if declare -F pl_report > /dev/null; then
      echo
      pl_report
    fi
    if ((code != 0)) && [[ -n "$log" && -r "$log" ]]; then
      echo
      echo "Last lines of the log ($log):"
      tail -n 25 "$log"
    fi
    if [[ -n "${PL_NEXT:-}" ]]; then
      echo
      echo "Next: ${PL_NEXT}"
    fi
  } | /usr/bin/python3 "${SLURM_SUBMIT_DIR:-.}/infra/slurm/notify.py" "$PL_MAIL" \
    "[purelane] ${state%% *}: ${purpose}"
  return 0
}
trap pl_notify EXIT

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
# scratch and the project directory are bound explicitly.
# A job submitted from a non-login shell (a plain ssh command) inherits no `module` function.
if ! declare -F module > /dev/null; then
  # shellcheck disable=SC1091  # CARC's module setup, on every node
  set +u && source /etc/profile.d/modules.sh && set -u
fi
module load apptainer
# Inside a job, Slurm sets SLURM_JOB_ACCOUNT; its /project2 directory is bound when it exists.
export APPTAINER_BIND="/scratch1/${USER}"
if [[ -n "${SLURM_JOB_ACCOUNT:-}" && -d "/project2/${SLURM_JOB_ACCOUNT}" ]]; then
  APPTAINER_BIND+=",/project2/${SLURM_JOB_ACCOUNT}"
fi

# One line of provenance per job, for the results registry. Containers have no git, so the
# commit is passed in as PURELANE_GIT_SHA (core_bind below). A checkout with uncommitted changes
# to tracked files gets "+dirty", which the registry refuses: such a run is not reproducible.
PL_GIT_SHA="$(git -C "${SLURM_SUBMIT_DIR:-.}" rev-parse HEAD 2>/dev/null || echo unknown)"
if [[ "$PL_GIT_SHA" != unknown ]] && ! git -C "${SLURM_SUBMIT_DIR:-.}" diff --quiet HEAD --; then
  PL_GIT_SHA+="+dirty"
fi
export PL_GIT_SHA
echo "job=${SLURM_JOB_ID:-local} name=${SLURM_JOB_NAME:-none} node=$(hostname) git=${PL_GIT_SHA}"

# Core images (core.sif, core-gpu.sif) install our packages editable under /opt/purelane, so a
# job binds the submitting checkout's packages over them and runs exactly the commit logged
# above (and sees it as PURELANE_GIT_SHA); only dependencies come from the image. A uv.lock that
# differs from the image's means the dependencies changed: rebuild the image first.
# shellcheck disable=SC2034  # read by the job scripts that source this file
core_bind=(--bind "${SLURM_SUBMIT_DIR:-.}/packages:/opt/purelane/packages:ro"
  --env "PURELANE_GIT_SHA=${PL_GIT_SHA}")
check_core_image() {
  if ! apptainer exec "$1" cat /opt/purelane/uv.lock | cmp -s - "${SLURM_SUBMIT_DIR:-.}/uv.lock"; then
    echo "uv.lock differs from the one in $1: rebuild the image" >&2
    exit 1
  fi
}

# A GPU that already holds memory when the job starts belongs to a process Slurm does not
# account for: on Oct 12 five vLLM jobs failed their memory check this way, and a training job
# shared its GPU with another user's 2-day-old process. GPU jobs call this first: the job
# requeues itself away from this node and keeps its id, so jobs that depend on it still wait.
pl_requeue_if_gpu_busy() {
  local used apps
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -1)
  # At job start every process on the GPU is someone else's, however little memory it holds.
  apps=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | wc -l)
  ((used > ${PL_GPU_BUSY_MIB:-2048} || apps > 0)) || return 0
  pl_requeue_off_node "GPU busy (${used} MiB, ${apps} processes)"
}

# Requeue this job, never to run on this node again; the job keeps its id, so dependent jobs
# still wait for it.
pl_requeue_off_node() {
  local node excluded
  node=$(hostname -s)
  excluded=$(scontrol show job "$SLURM_JOB_ID" | sed -n 's/.*ExcNodeList=\([^ ]*\).*/\1/p')
  [[ $excluded == "(null)" ]] && excluded=""
  echo "$1 on ${node}: requeueing without ${node}."
  # A running job's node list cannot be changed ("Job is no longer pending", job 13423433), and
  # requeueing kills this script at once. So a small helper job waits until this one is pending
  # and held, excludes the node and releases it.
  sbatch --quiet --account="${SLURM_JOB_ACCOUNT}" --partition=main --time=00:10:00 --mem=200M \
    --job-name="requeue-${SLURM_JOB_ID}" --output=/dev/null --wrap="
      for _ in \$(seq 60); do
        squeue -h -j ${SLURM_JOB_ID} -o %T | grep -q PENDING && break
        sleep 5
      done
      scontrol update JobId=${SLURM_JOB_ID} ExcNodeList=${excluded:+$excluded,}${node}
      scontrol release ${SLURM_JOB_ID}"
  scontrol requeuehold "$SLURM_JOB_ID"
  PL_MAIL=""  # not finished: no "completed" email
  exit 0
}
