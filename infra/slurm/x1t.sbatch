#!/usr/bin/env bash
# X1 translation (ADR-0037; purelane_bench.attacks.multilingual) on one GPU: G2 translates each
# injection and one benign host sentence into six languages, Purelane sanitizes every rendering
# (core-gpu.sif), and G1 answers with no defense and through Purelane. The state file must exist
# (the X2/X5 one from purelane-bench adaptive-init). chat.py resumes partial response files.
#
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_DIR=<dir with state.jsonl>,\
#   PL_CHECKPOINT=<ckpt>,PL_POINT=balanced infra/slurm/x1t.sbatch
#SBATCH --job-name=pl-x1t
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=03:00:00
#SBATCH --output=pl-x1t-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_DIR:?set PL_DIR to the X1 translation directory (state.jsonl)}"
: "${PL_CHECKPOINT:?set PL_CHECKPOINT to the attacked checkpoint}"
: "${PL_POINT:=balanced}"
# The translator: G2 (ADR-0003 pin), thinking off; G1 answers.
: "${PL_WRITER:=Qwen/Qwen3.5-9B@c202236235762e1c871ad0ccb60c8ee5ba337b9a}"
G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
: "${PL_PURPOSE:=X1 translation in $PL_DIR}"
pl_report() {
  echo "X1 translation directory: $PL_DIR"
  [[ -r "$PL_DIR/report.json" ]] && head -40 "$PL_DIR/report.json"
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
[[ -e "$PL_DIR/translate.requests.jsonl" ]] || "${core[@]}" x1t-requests --dir "$PL_DIR"
chat "$PL_WRITER" "$PL_DIR/translate.requests.jsonl" "$PL_DIR/translate.responses.jsonl" text-only
"${core[@]}" x1t-collect --dir "$PL_DIR"
"${core[@]}" x1t-final --dir "$PL_DIR" --checkpoint "$PL_CHECKPOINT" --point "$PL_POINT"
chat "$G1" "$PL_DIR/g1.requests.jsonl" "$PL_DIR/g1.responses.jsonl"
"${core[@]}" x1t-report --dir "$PL_DIR"
