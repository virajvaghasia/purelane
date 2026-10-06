#!/usr/bin/env bash
# vLLM chat generation in the pinned gen image (PLAN §5): D's labeling, QA and paraphrase
# requests, generator answers and judge verdicts all go through infra/gen/chat.py.
# Resumable: --resume skips keys already in the responses file, so a preempted or timed-out
# job is resubmitted as is. Models must already be in $HF_HOME (download_model.sh).
#
#   sbatch --account="$PL_ACCOUNT" \
#     --export=ALL,PL_MODEL=google/gemma-4-31B-it,PL_REVISION=<pin>,PL_REQUESTS=<in>,PL_RESPONSES=<out> \
#     infra/slurm/generate.sbatch
#
# Gemma 4 31B in bf16 needs about 62 GB: add --constraint=a100-80gb, or request two L40S/A40
# GPUs (--gpus-per-task=l40s:2) with PL_TP=2.
#SBATCH --job-name=pl-generate
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=a100:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=04:00:00
#SBATCH --output=pl-generate-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_MODEL:?set PL_MODEL to the pinned repo id}"
: "${PL_REVISION:?set PL_REVISION to the pinned 40-character commit}"
: "${PL_REQUESTS:?set PL_REQUESTS to the chat requests JSONL}"
: "${PL_RESPONSES:?set PL_RESPONSES to the chat responses JSONL}"

# CARC's vLLM example: spawn workers, skip the FlashInfer sampler, and give each job its own port.
export VLLM_WORKER_MULTIPROC_METHOD=spawn
export VLLM_USE_FLASHINFER_SAMPLER=0
export VLLM_PORT=$((20000 + SLURM_JOB_ID % 20000))

extra=()
if [[ -n "${PL_TEXT_ONLY:-}" ]]; then extra+=(--text-only); fi

nvidia-smi
apptainer exec --nv "$PL_IMAGES/gen.sif" python "$SLURM_SUBMIT_DIR/infra/gen/chat.py" \
  --model "$PL_MODEL" --revision "$PL_REVISION" \
  --requests "$PL_REQUESTS" --responses "$PL_RESPONSES" \
  --dtype "${PL_DTYPE:-bfloat16}" --tensor-parallel-size "${PL_TP:-1}" \
  --max-model-len "${PL_MAX_LEN:-8192}" --resume "${extra[@]}"
