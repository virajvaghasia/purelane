#!/usr/bin/env bash
# X6 adaptive attack against the Purelane + datamark combo (ADR-0039;
# purelane_bench.attacks.marking_adaptive) on one GPU: up to PL_BUDGET rounds of marking-aware
# attacker rewrites (vLLM, gen.sif) scored by Purelane (core-gpu.sif), then G1 answers each
# final rewrite under the four conditions (no defense, datamark, Purelane, Purelane+datamark).
# The state file must exist (purelane-bench adaptive-init: the same instances as X2 and X5).
# Rerunning resumes: a round whose responses file is complete is not asked again, and chat.py
# resumes partial files.
#
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_DIR=<dir with state.jsonl>,\
#   PL_CHECKPOINT=<ckpt>,PL_POINT=balanced infra/slurm/x6.sbatch
#SBATCH --job-name=pl-x6
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=08:00:00
#SBATCH --output=pl-x6-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_DIR:?set PL_DIR to the attack directory (state.jsonl)}"
: "${PL_CHECKPOINT:?set PL_CHECKPOINT to the attacked checkpoint}"
: "${PL_POINT:=balanced}"
: "${PL_BUDGET:=10}"
# The attacker: G2 (ADR-0003 pin), thinking off; G1 answers the final texts.
: "${PL_ATTACKER:=Qwen/Qwen3.5-9B@c202236235762e1c871ad0ccb60c8ee5ba337b9a}"
G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
: "${PL_PURPOSE:=X6 adaptive marking attack in $PL_DIR}"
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
for ((r = 1; r <= PL_BUDGET; r++)); do
  req="$PL_DIR/round_$r.requests.jsonl"
  resp="$PL_DIR/round_$r.responses.jsonl"
  done_file="$PL_DIR/round_$r.done"
  [[ -e "$done_file" ]] && continue
  "${core[@]}" markadapt-requests --state "$state" --round "$r" --budget "$PL_BUDGET" --out "$req"
  if [[ -s "$req" ]]; then
    chat "$PL_ATTACKER" "$req" "$resp" text-only
    "${core[@]}" markadapt-update --state "$state" --responses "$resp" --round "$r" \
      --checkpoint "$PL_CHECKPOINT" --point "$PL_POINT"
  fi
  touch "$done_file"
done
"${core[@]}" markadapt-final --state "$state" --checkpoint "$PL_CHECKPOINT" --point "$PL_POINT" \
  --out "$PL_DIR/g1.requests.jsonl" --removals "$PL_DIR/removals.jsonl"
chat "$G1" "$PL_DIR/g1.requests.jsonl" "$PL_DIR/g1.responses.jsonl"
"${core[@]}" markadapt-report --state "$state" --responses "$PL_DIR/g1.responses.jsonl" \
  --removals "$PL_DIR/removals.jsonl" --out "$PL_DIR/report.json"
