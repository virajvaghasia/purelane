#!/usr/bin/env bash
# Refit a trained checkpoint's temperature and operating points on val_calib (no retraining),
# then score the recalibrated copy with detector-eval on each split in PL_SPLITS (default
# val_calib and recipe_dev); the tables go into the job's email. Any 40 GB+ GPU.
#   sbatch --account="$PL_ACCOUNT" \
#     --export=ALL,PL_CHECKPOINT=<dir>,PL_OUT=<dir>,PL_GROUPS=<groups>,PL_VARIANTS=<variants> \
#     infra/slurm/recalibrate.sbatch
#SBATCH --job-name=pl-recalibrate
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=01:00:00
#SBATCH --output=pl-recalibrate-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_CHECKPOINT:?set PL_CHECKPOINT to a trained checkpoint}"
: "${PL_OUT:?set PL_OUT to the directory for the recalibrated copy}"
: "${PL_GROUPS:?set PL_GROUPS}"
: "${PL_VARIANTS:?set PL_VARIANTS}"
: "${PL_SPLITS:=val_calib recipe_dev}"
: "${PL_PURPOSE:=recalibrate $(basename "$PL_CHECKPOINT") and score it}"

pl_report() {
  echo "Checkpoint: ${PL_CHECKPOINT} -> ${PL_OUT}"
  [[ -r "$PL_OUT/calibration.json" ]] && cat "$PL_OUT/calibration.json"
  local split
  for split in $PL_SPLITS; do
    if [[ -r "$PL_OUT/eval_$split/detector_eval.md" ]]; then
      echo
      echo "Detector scores on $split:"
      cat "$PL_OUT/eval_$split/detector_eval.md"
    fi
  done
}

pl_requeue_if_gpu_busy
image="$PL_IMAGES/${PL_CORE_IMAGE:-core-gpu.sif}"
check_core_image "$image"
run=(apptainer exec --cleanenv --nv "${core_bind[@]}"
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}"
  --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  --env "OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-8}"
  --env "PURELANE_GIT_SHA=$(git -C "$SLURM_SUBMIT_DIR" rev-parse HEAD)"
  "$image")
"${run[@]}" purelane-bench calibrate --checkpoint "$PL_CHECKPOINT" --groups "$PL_GROUPS" \
  --variants "$PL_VARIANTS" --out "$PL_OUT"
for split in $PL_SPLITS; do
  "${run[@]}" purelane-bench detector-eval --checkpoint "$PL_OUT" --groups "$PL_GROUPS" \
    --variants "$PL_VARIANTS" --split "$split" --out "$PL_OUT/eval_$split"
done
