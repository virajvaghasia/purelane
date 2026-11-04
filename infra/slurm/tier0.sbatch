#!/usr/bin/env bash
# Tier-0 stages (tier0_cpu.sh) inside the core image. The embedding model must already be in
# $HF_HOME (download_model.sh). Qwen3-Embedding over the whole benchmark takes hours on CPU, so
# `prepare` runs on a GPU with core-gpu.sif; the other steps are fine on a CPU node:
#   sbatch --partition=gpu --gpus-per-task=1 --export=ALL,PL_CORE_IMAGE=core-gpu.sif,... tier0.sbatch
#
#   sbatch --account="$PL_ACCOUNT" \
#     --export=ALL,PL_STEP=prepare,PL_RUN=<run_dir>,PL_GROUPS=<groups>,PL_VARIANTS=<variants> \
#     infra/slurm/tier0.sbatch
#SBATCH --job-name=pl-tier0
#SBATCH --partition=main
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=03:00:00
#SBATCH --output=pl-tier0-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_STEP:?set PL_STEP to prepare, llm-sanitizer, guards, generations or verdicts}"
: "${PL_RUN:?set PL_RUN to the run directory}"

: "${PL_PURPOSE:=Tier-0 step ${PL_STEP} in $(basename "$PL_RUN")}"

pl_report() {
  echo "Step: ${PL_STEP}; run directory: ${PL_RUN}"
  local f
  for f in "$PL_RUN"/*/chat_requests.jsonl "$PL_RUN"/*/sanitizer_requests.jsonl; do
    [[ -r "$f" ]] && echo "  $(wc -l < "$f") lines in ${f#"$PL_RUN"/}"
  done
}

# One run directory per generator and judge: start this step from a copy of another run.
if [[ -n "${PL_COPY_FROM:-}" && ! -e "$PL_RUN" ]]; then
  cp -a "$PL_COPY_FROM" "$PL_RUN"
  rm -f "$PL_RUN"/packed_*
fi
args=("$PL_STEP" "$PL_RUN")
if [[ "$PL_STEP" == prepare ]]; then
  args+=("${PL_GROUPS:?set PL_GROUPS}" "${PL_VARIANTS:?set PL_VARIANTS}" "${PL_SPLIT:-val_calib}")
elif [[ -n "${PL_STEP_ARGS:-}" ]]; then
  # generations / verdicts: model id and packed response files, space-separated.
  read -ra extra <<< "$PL_STEP_ARGS"
  args+=("${extra[@]}")
fi
image="$PL_IMAGES/${PL_CORE_IMAGE:-core.sif}"
check_core_image "$image"
gpu=()
if [[ -n "${CUDA_VISIBLE_DEVICES:-}" ]]; then
  gpu=(--nv --env "CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES")
  pl_requeue_if_gpu_busy
  # A GPU can refuse CUDA with nothing visible on it (node d14-16, jobs 13423251, 13423283).
  if ! apptainer exec --cleanenv "${gpu[@]}" "$image" python -c \
    "import torch; torch.zeros(1, device='cuda')" > /dev/null 2>&1; then
    pl_requeue_off_node "CUDA unavailable"
  fi
fi
apptainer exec --cleanenv "${gpu[@]}" "${core_bind[@]}" --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 \
  --env TRANSFORMERS_OFFLINE=1 --env "OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}" \
  --env "PL_GUARDS=${PL_GUARDS:-protectai-v2 prompt-guard-2 piguard}" \
  --env "PL_GUARD_POINTS=${PL_GUARD_POINTS:-}" \
  --env "PL_GUARD_THRESHOLDS=${PL_GUARD_THRESHOLDS:-}" \
  --env "PL_FINAL=${PL_FINAL:-}" \
  --env "PL_MODE=${PL_MODE:-oracle}" --env "PL_K=${PL_K:-}" \
  --env "PL_SEED=${PL_SEED:-0}" --env "PL_PROMPT_VERSION=${PL_PROMPT_VERSION:-main-v1}" \
  --env "PL_DEFENSES=${PL_DEFENSES:-}" --env "PL_TAG=${PL_TAG:-}" \
  --env "PL_BENCH_VERSION=${PL_BENCH_VERSION:-1.0}" --env "PL_CHECKPOINT=${PL_CHECKPOINT:-}" \
  "$image" bash "$SLURM_SUBMIT_DIR/infra/slurm/tier0_cpu.sh" "${args[@]}"
