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
# Any 40 GB+ GPU (A100, A40, L40S) by default: asking for one card type waits much longer
# (A100-80GB only: 2.5 days in queue on Oct 7-9; any of the three: minutes). Gemma 4 31B in bf16
# needs about 62 GB: submit with --gpus-per-task=2 and the model is split across both GPUs
# (tensor parallelism follows the number of GPUs Slurm assigns unless PL_TP is set).
#SBATCH --job-name=pl-generate
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=04:00:00
#SBATCH --output=pl-generate-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_MODEL:?set PL_MODEL to the pinned repo id}"
: "${PL_REVISION:?set PL_REVISION to the pinned 40-character commit}"
: "${PL_REQUESTS:?set PL_REQUESTS to the chat requests JSONL}"
: "${PL_RESPONSES:?set PL_RESPONSES to the chat responses JSONL}"
: "${PL_PURPOSE:=answer $(basename "$PL_REQUESTS") with ${PL_MODEL##*/}}"

pl_report() {
  local asked answered=0
  asked=$(wc -l < "$PL_REQUESTS")
  [[ -r "$PL_RESPONSES" ]] && answered=$(wc -l < "$PL_RESPONSES")
  echo "Model: ${PL_MODEL}@${PL_REVISION:0:7}, dtype ${PL_DTYPE:-bfloat16}, $(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1)"
  echo "Answered ${answered} of ${asked} requests from ${PL_REQUESTS}"
  echo "Answers: ${PL_RESPONSES}"
  if ((answered < asked)); then
    echo "Not finished: resubmit the same job; it resumes from the answers already written."
  fi
}

# CARC's vLLM example: spawn workers, skip the FlashInfer sampler, and give each job its own port.
export VLLM_WORKER_MULTIPROC_METHOD=spawn
export VLLM_USE_FLASHINFER_SAMPLER=0
export VLLM_PORT=$((20000 + SLURM_JOB_ID % 20000))

: "${PL_TP:=$(awk -F, '{print NF}' <<< "${CUDA_VISIBLE_DEVICES:-0}")}"

extra=()
if [[ -n "${PL_TEXT_ONLY:-}" ]]; then extra+=(--text-only); fi

# --cleanenv, as in CARC's Apptainer example: the host's module environment (CC=/apps/.../gcc,
# LD_LIBRARY_PATH) otherwise leaks into the container, and torch.compile then calls a host
# compiler path that does not exist inside it (job 12770689, Oct 6). Only what vLLM needs is
# passed through, including the GPU Slurm assigned.
run=(apptainer exec --nv --cleanenv
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}"
  --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  --env "VLLM_WORKER_MULTIPROC_METHOD=$VLLM_WORKER_MULTIPROC_METHOD"
  --env "VLLM_USE_FLASHINFER_SAMPLER=$VLLM_USE_FLASHINFER_SAMPLER"
  --env "VLLM_PORT=$VLLM_PORT" --env "VLLM_CACHE_ROOT=$PL_SCRATCH/vllm-cache"
  --env "TRITON_CACHE_DIR=$PL_SCRATCH/triton-cache"
  "$PL_IMAGES/gen.sif")

nvidia-smi

# A GPU that is not empty at the start fails vLLM's memory check: on Oct 12 five jobs found
# 10-37 GB already taken by a process Slurm did not account for. The job then requeues itself
# away from this node. It keeps its id, so jobs that depend on it still wait for it.
used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | sort -n | tail -1)
if ((used > ${PL_GPU_BUSY_MIB:-2048})); then
  node=$(hostname -s)
  excluded=$(scontrol show job "$SLURM_JOB_ID" | sed -n 's/.*ExcNodeList=\([^ ]*\).*/\1/p')
  [[ $excluded == "(null)" ]] && excluded=""
  echo "GPU already holds ${used} MiB on ${node}: requeueing without ${node}."
  scontrol update JobId="$SLURM_JOB_ID" ExcNodeList="${excluded:+$excluded,}$node"
  scontrol requeue "$SLURM_JOB_ID"
  exit 0
fi

"${run[@]}" python3 -c \
  "import vllm; assert vllm.__version__ == '0.30.0', vllm.__version__; print('vllm', vllm.__version__)"
"${run[@]}" python3 "$SLURM_SUBMIT_DIR/infra/gen/chat.py" \
  --model "$PL_MODEL" --revision "$PL_REVISION" \
  --requests "$PL_REQUESTS" --responses "$PL_RESPONSES" \
  --dtype "${PL_DTYPE:-bfloat16}" --tensor-parallel-size "${PL_TP:-1}" \
  --max-model-len "${PL_MAX_LEN:-8192}" --resume "${extra[@]}"
