#!/usr/bin/env bash
# One purelane-bench CLI call inside core.sif, on a CPU node; arguments in PL_ARGS
# (space-separated, no quoting). Used by tier0_chain.sh for light steps such as pack-requests.
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_ARGS="run pack-requests --run <dir> ..." \
#     infra/slurm/step.sbatch
#SBATCH --job-name=pl-step
#SBATCH --partition=main
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=01:00:00
#SBATCH --output=pl-step-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_ARGS:?set PL_ARGS to the purelane-bench arguments}"
image="$PL_IMAGES/core.sif"
check_core_image "$image"
read -ra args <<< "$PL_ARGS"
apptainer exec --cleanenv "${core_bind[@]}" --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 \
  --env TRANSFORMERS_OFFLINE=1 "$image" purelane-bench "${args[@]}"
