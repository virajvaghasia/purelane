#!/usr/bin/env bash
# Tier-0 CPU stages (tier0_cpu.sh) inside core.sif on a CPU node: no GPU queue. The embedding
# model must already be in $HF_HOME (download_model.sh).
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
: "${PL_STEP:?set PL_STEP to prepare, llm-sanitizer or guards}"
: "${PL_RUN:?set PL_RUN to the run directory}"

args=("$PL_STEP" "$PL_RUN")
if [[ "$PL_STEP" == prepare ]]; then
  args+=("${PL_GROUPS:?set PL_GROUPS}" "${PL_VARIANTS:?set PL_VARIANTS}" "${PL_SPLIT:-val_calib}")
fi
apptainer exec --cleanenv --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 \
  --env TRANSFORMERS_OFFLINE=1 --env "OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}" \
  --env "PL_GUARDS=${PL_GUARDS:-protectai-v2 prompt-guard-2 piguard}" \
  "$PL_IMAGES/core.sif" bash "$SLURM_SUBMIT_DIR/infra/slurm/tier0_cpu.sh" "${args[@]}"
