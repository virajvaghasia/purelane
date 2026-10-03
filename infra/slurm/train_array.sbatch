#!/usr/bin/env bash
# Detector sweep as a job array: one array index per config line (PLAN §8, §14).
# Template: the training command lands with WP 16. Sweeps default to Kaggle; CARC runs the
# final 3-seed models on one platform and precision.
#   sbatch --account="$PL_ACCOUNT" --array=0-17%4 \
#     --export=ALL,PL_SWEEP=research/configs/<sweep>.txt infra/slurm/train_array.sbatch
#SBATCH --job-name=pl-train
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=a100:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
#SBATCH --output=pl-train-%A_%a.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_SWEEP:?set PL_SWEEP to a file with one config path per line}"

config="$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$PL_SWEEP")"
: "${config:?no config on line $((SLURM_ARRAY_TASK_ID + 1)) of $PL_SWEEP}"
echo "would train: $config (WP 16)" >&2
exit 1
