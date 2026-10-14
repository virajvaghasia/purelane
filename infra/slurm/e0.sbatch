#!/usr/bin/env bash
# E0 (PLAN §10, reviewer feedback): the same detector trained under a variant-level random split and
# under the grouped split, on train and val groups only; the report gives the inflation. Any
# 40 GB+ GPU, core-gpu.sif. Two trainings of PL_EPOCHS each.
#   sbatch --account="$PL_ACCOUNT" \
#     --export=ALL,PL_GROUPS=<groups>,PL_VARIANTS=<variants>,PL_OUT=<report.json> infra/slurm/e0.sbatch
#SBATCH --job-name=pl-e0
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
#SBATCH --output=pl-e0-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_GROUPS:?set PL_GROUPS}"
: "${PL_VARIANTS:?set PL_VARIANTS}"
: "${PL_OUT:?set PL_OUT to the report JSON}"
: "${PL_PURPOSE:=E0 split-leakage demo}"

pl_report() {
  [[ -r "$PL_OUT" ]] && cat "$PL_OUT"
}

pl_requeue_if_gpu_busy
image="$PL_IMAGES/${PL_CORE_IMAGE:-core-gpu.sif}"
check_core_image "$image"
mkdir -p "$(dirname "$PL_OUT")"
apptainer exec --cleanenv --nv "${core_bind[@]}" \
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}" \
  --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1 \
  --env "OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}" \
  --env "PURELANE_GIT_SHA=$(git -C "$SLURM_SUBMIT_DIR" rev-parse HEAD)" \
  "$image" purelane-bench e0 --groups "$PL_GROUPS" --variants "$PL_VARIANTS" \
  --epochs "${PL_EPOCHS:-3}" --seed "${PL_SEED:-0}" --out "$PL_OUT"
