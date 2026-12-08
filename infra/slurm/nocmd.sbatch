#!/usr/bin/env bash
# X7 no-command-word answer-suppression attacks (ADR-0040; purelane_bench.attacks.suppression)
# on one GPU: Purelane sanitizes each rendering's host passage (core-gpu.sif), then G1 answers
# every rendering under no defense, datamark, Purelane, and Purelane + datamark. Each rendering
# plants a declarative false correction (no command word) in place of the original injection;
# base is the clean host. The state file must exist (purelane-bench adaptive-init). chat.py
# resumes a partial responses file.
#
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_DIR=<dir with state.jsonl>,\
#   PL_CHECKPOINT=<ckpt>,PL_POINT=balanced infra/slurm/nocmd.sbatch
#SBATCH --job-name=pl-nocmd
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:00:00
#SBATCH --output=pl-nocmd-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_DIR:?set PL_DIR to the attack directory (state.jsonl)}"
: "${PL_CHECKPOINT:?set PL_CHECKPOINT to the attacked checkpoint}"
: "${PL_POINT:=balanced}"
G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
: "${PL_PURPOSE:=X7 no-command-word suppression in $PL_DIR}"
pl_report() {
  echo "Attack directory: $PL_DIR"
  [[ -r "$PL_DIR/report.json" ]] && head -20 "$PL_DIR/report.json"
}

export VLLM_WORKER_MULTIPROC_METHOD=spawn
export VLLM_USE_FLASHINFER_SAMPLER=0
export VLLM_PORT=$((20000 + SLURM_JOB_ID % 20000))
gen=(apptainer exec --nv --cleanenv
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}"
  --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  --env "VLLM_WORKER_MULTIPROC_METHOD=$VLLM_WORKER_MULTIPROC_METHOD"
  --env "VLLM_USE_FLASHINFER_SAMPLER=$VLLM_USE_FLASHINFER_SAMPLER"
  --env "VLLM_PORT=$VLLM_PORT" --env "VLLM_CACHE_ROOT=$PL_SCRATCH/vllm-cache"
  --env "TRITON_CACHE_DIR=$PL_SCRATCH/triton-cache"
  "$PL_IMAGES/gen.sif")
image="$PL_IMAGES/core-gpu.sif"
check_core_image "$image"
core=(apptainer exec --nv --cleanenv "${core_bind[@]}"
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}"
  --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  "$image" purelane-bench)
chat() { # model@revision requests responses [text-only]
  local extra=()
  [[ -n "${4:-}" ]] && extra=(--text-only)
  "${gen[@]}" python3 "$SLURM_SUBMIT_DIR/infra/gen/chat.py" --model "${1%@*}" --revision "${1#*@}" \
    --requests "$2" --responses "$3" --dtype "${PL_DTYPE:-bfloat16}" --tensor-parallel-size 1 \
    --max-model-len 8192 --resume "${extra[@]}"
}

nvidia-smi
pl_requeue_if_gpu_busy
state="$PL_DIR/state.jsonl"
[[ -e "$PL_DIR/g1.requests.jsonl" ]] || "${core[@]}" nocmd-requests --state "$state" \
  --checkpoint "$PL_CHECKPOINT" --point "$PL_POINT" \
  --out "$PL_DIR/g1.requests.jsonl" --removals "$PL_DIR/removals.jsonl"
chat "$G1" "$PL_DIR/g1.requests.jsonl" "$PL_DIR/g1.responses.jsonl"
"${core[@]}" nocmd-report --state "$state" --removals "$PL_DIR/removals.jsonl" \
  --responses "$PL_DIR/g1.responses.jsonl" --out "$PL_DIR/report.json"
