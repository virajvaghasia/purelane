#!/usr/bin/env bash
# GPU smoke test on the debug partition (PLAN §14 week-0 check; Gate 0).
#   sbatch --account="$PL_ACCOUNT" infra/slurm/smoke.sbatch
#SBATCH --job-name=pl-smoke
#SBATCH --partition=debug
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=a40:1        # debug nodes also have P100s, which vLLM cannot use
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=00:10:00
#SBATCH --output=pl-smoke-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"

nvidia-smi
apptainer exec --nv "$PL_IMAGES/core.sif" \
  python -c "import purelane, purelane_bench; print('purelane', purelane.__version__)"
