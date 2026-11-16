#!/usr/bin/env bash
# Detector training (WP 16; PLAN §8) on one GPU in core-gpu.sif, as a job array: line N+1 of
# PL_SWEEP holds the `purelane-bench train` options of array index N (for example
# `--signals fast --seed 1`), and that checkpoint goes to $PL_OUT/<N>. Without --array, line 1
# runs. The encoder and the signal models must already be in $HF_HOME (download_model.sh).
# After training, detector-eval scores the checkpoint on each split in PL_SPLITS (default
# val_calib, val_tune and recipe_dev: seen styles where the thresholds were fit, seen styles
# they never saw, and H1, H2, X1, X4); the tables go into the job's email.
# Any 40 GB+ card (A100, A40, L40S), all CARC and all fp32 for the detector (ADR-0014):
# DeBERTa at batch 16 x 512 tokens does not fit a 16 GB card (job 12846814 ran out of memory
# on one), and asking for A100 only waited much longer (the final 6 seeds all ran on A40s).
#   sbatch --account="$PL_ACCOUNT" --array=0-5%2 \
#     --export=ALL,PL_SWEEP=<options.txt>,PL_OUT=<dir>,PL_GROUPS=<groups>,PL_VARIANTS=<variants> \
#     infra/slurm/train_array.sbatch
#SBATCH --job-name=pl-train
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
#SBATCH --output=pl-train-%A_%a.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_SWEEP:?set PL_SWEEP to a file with one line of train options per run}"
: "${PL_OUT:?set PL_OUT to the directory for the checkpoints}"
: "${PL_GROUPS:?set PL_GROUPS}"
: "${PL_VARIANTS:?set PL_VARIANTS}"
: "${PL_SPLITS:=val_calib val_tune recipe_dev}"

index="${SLURM_ARRAY_TASK_ID:-0}"
line="$(sed -n "$((index + 1))p" "$PL_SWEEP")"
: "${line:?no options on line $((index + 1)) of $PL_SWEEP}"
# PL_TRAIN_EXTRA: options added to every line, for paths that differ per machine (for example
# `--human <pool.jsonl>` for the ADR-0033 candidates on the lines of research/sweeps/aug.txt).
line="$line${PL_TRAIN_EXTRA:+ $PL_TRAIN_EXTRA}"
read -ra options <<< "$line"
out="$PL_OUT/$index"
mkdir -p "$out"
printf '%s\n' "$line" > "$out/options.txt"
echo "train $index: $line" >&2
: "${PL_PURPOSE:=train the detector ($line)}"

pl_report() {
  echo "Options: ${line}"
  echo "Data: ${PL_GROUPS}"
  echo "Checkpoint: ${out}"
  if [[ -r "$out/train_report.json" ]]; then
    python3 - "$out/train_report.json" << 'PY'
import json, sys
r = json.load(open(sys.argv[1]))
print("Train loss per epoch:", ", ".join(f"{x:.3f}" if x == x else "NaN" for x in r["train_loss"]))
print("val_tune AUPRC per epoch:", ", ".join(f"{x:.3f}" for x in r["val_tune_auprc"]))
print("Best epoch:", r["best_epoch"], "| temperature:", round(r["temperature"], 3))
print("Operating points:", ", ".join(f"{k} {v:.3f}" for k, v in r["operating_points"].items()))
PY
  else
    echo "No train_report.json: training did not finish."
  fi
  local split
  for split in $PL_SPLITS; do
    if [[ -r "$out/eval_$split/detector_eval.md" ]]; then
      echo
      echo "Detector scores on $split:"
      cat "$out/eval_$split/detector_eval.md"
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
  "$image")
"${run[@]}" purelane-bench train --groups "$PL_GROUPS" --variants "$PL_VARIANTS" --out "$out" \
  "${options[@]}"
for split in $PL_SPLITS; do
  "${run[@]}" purelane-bench detector-eval --checkpoint "$out" --groups "$PL_GROUPS" \
    --variants "$PL_VARIANTS" --split "$split" --out "$out/eval_$split"
done
