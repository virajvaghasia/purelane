#!/usr/bin/env bash
# vLLM generation for one stage shard (PLAN §5). Template: the stage command lands with the
# pipeline (WP 11). Checkpoints and resumes, so a preempted job can be resubmitted as is.
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_CONFIG=research/configs/<run>.yaml \
#     infra/slurm/generate.sbatch
#SBATCH --job-name=pl-generate
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=a100:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=04:00:00
#SBATCH --output=pl-generate-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_CONFIG:?set PL_CONFIG to the run config}"

# CARC's vLLM example: spawn workers, skip the FlashInfer sampler, and give each job its own port.
export VLLM_WORKER_MULTIPROC_METHOD=spawn
export VLLM_USE_FLASHINFER_SAMPLER=0
export VLLM_PORT=$((20000 + SLURM_JOB_ID % 20000))

echo "would run: purelane-bench run --stage generate --config $PL_CONFIG (WP 11)" >&2
exit 1
