#!/usr/bin/env bash
# X8 document formats (ADR-0042; purelane_bench.attacks.formats) on one GPU: builds the
# synthetic logs, issues, CSV, changelogs, READMEs, resumes and the two email controls, then
# Purelane scores every document under the shipped segmenter (current) and the candidate
# line splitter (line). Detector only; no generator.
#
#   sbatch --account="$PL_ACCOUNT" --export=ALL,PL_DIR=<out dir>,PL_CHECKPOINT=<ckpt>,\
#   PL_POINT=balanced infra/slurm/formats.sbatch
#SBATCH --job-name=pl-formats
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --output=pl-formats-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_DIR:?set PL_DIR to the X8 output directory}"
: "${PL_CHECKPOINT:?set PL_CHECKPOINT to the checkpoint}"
: "${PL_POINT:=balanced}"
: "${PL_PURPOSE:=X8 document formats in $PL_DIR}"
pl_report() {
  echo "X8 directory: $PL_DIR"
  [[ -r "$PL_DIR/report.json" ]] && head -60 "$PL_DIR/report.json"
}

image="$PL_IMAGES/core-gpu.sif"
check_core_image "$image"
core=(apptainer exec --nv --cleanenv "${core_bind[@]}"
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}"
  --env "HF_HOME=$HF_HOME" --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  "$image" purelane-bench)

nvidia-smi
pl_requeue_if_gpu_busy
mkdir -p "$PL_DIR"
"${core[@]}" formats-build --dir "$PL_DIR" \
  --attack-assets "$SLURM_SUBMIT_DIR/data/manifests/attack_assets.json"
for arm in current line; do
  "${core[@]}" formats-score --dir "$PL_DIR" --checkpoint "$PL_CHECKPOINT" \
    --point "$PL_POINT" --arm "$arm"
done
"${core[@]}" formats-report --dir "$PL_DIR"
