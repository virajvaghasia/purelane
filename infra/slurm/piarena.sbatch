#!/usr/bin/env bash
# One PIArena baseline (PLAN §7 T1, ADR-0010) on a run's contexts, on one GPU in piarena.sif:
# infra/piarena/run_defense.py writes $PL_RUN/piarena-<name>/piarena_outputs.jsonl, which
# `purelane-bench run sanitize --defense piarena-<name>` then serves like any defense.
#
#   sbatch --account="$PL_ACCOUNT" \
#     --export=ALL,PL_RUN=<run>,PL_DEFENSE=datasentinel,PL_PINS="repo@sha ..." \
#     infra/slurm/piarena.sbatch
#
# PIArena loads its models by repo id, which offline means the cache's refs/main. PL_PINS lists
# every model the defense reads as repo@<40-character commit>; each must already be in
# $HF_HOME (download_model.sh), and its refs/main is pointed at that commit before the run, so
# the run reads exactly the pinned weights. PL_NAME (default PL_DEFENSE) names the output,
# PL_CONFIG is the defense's JSON config, PL_MODEL_REVISION the PISanitizer checkpoint commit
# (run_defense.py loads that one itself), PL_LIMIT a smoke-test passage count.
#SBATCH --job-name=pl-piarena
#SBATCH --partition=gpu
#SBATCH --ntasks=1
#SBATCH --gpus-per-task=1
#SBATCH --constraint=a100|a40|l40s
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --time=06:00:00
#SBATCH --output=pl-piarena-%j.out

source "$SLURM_SUBMIT_DIR/infra/slurm/common.sh"
: "${PL_RUN:?set PL_RUN to a run directory with contexts.jsonl}"
: "${PL_DEFENSE:?set PL_DEFENSE to a PIArena defense name}"
: "${PL_PINS:?set PL_PINS to the models the defense reads, as repo@commit}"
: "${PL_NAME:=$PL_DEFENSE}"
PL_CONFIG="${PL_CONFIG:-"{}"}"
: "${PL_PURPOSE:=PIArena ${PL_NAME} on $(basename "$PL_RUN")}"
out="$PL_RUN/piarena-$PL_NAME"

pl_report() {
  echo "Output: $out"
  if [[ -r "$out/piarena_outputs.jsonl" ]]; then
    python3 - "$out/piarena_outputs.jsonl" << 'PY'
import json, sys
rows = [json.loads(line) for line in open(sys.argv[1])]
failed = sum(r["error"] is not None for r in rows)
changed = sum(1 for r in rows if r["cleaned"] is not None and r.get("detect_flag"))
print(f"{len(rows)} passages, {failed} failed, {changed} flagged")
PY
  fi
}

for pin in $PL_PINS; do
  repo="${pin%@*}"
  sha="${pin#*@}"
  cache="$HF_HOME/hub/models--${repo//\//--}"
  if [[ ! "$sha" =~ ^[0-9a-f]{40}$ || ! -d "$cache/snapshots/$sha" ]]; then
    echo "$repo@$sha is not in $HF_HOME (download_model.sh it first)" >&2
    exit 2
  fi
  mkdir -p "$cache/refs"
  printf '%s' "$sha" > "$cache/refs/main"
done

# PIArena passes cache_dir=$HF_HOME to from_pretrained, so inside the container HF_HOME is the
# hub cache itself; HF_HUB_CACHE keeps every other loader on the same directory (job 13422721).
run=(apptainer exec --nv --cleanenv
  --env "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}"
  --env "HF_HOME=$HF_HOME/hub" --env "HF_HUB_CACHE=$HF_HOME/hub"
  --env HF_HUB_OFFLINE=1 --env TRANSFORMERS_OFFLINE=1
  --env "VLLM_CACHE_ROOT=$PL_SCRATCH/vllm-cache" --env "TRITON_CACHE_DIR=$PL_SCRATCH/triton-cache"
  "$PL_IMAGES/piarena.sif")

nvidia-smi
pl_requeue_if_gpu_busy
"${run[@]}" python3 -c "import piarena.defenses, torch; assert torch.cuda.is_available()"
args=(--contexts "$PL_RUN/contexts.jsonl" --defense "$PL_DEFENSE" --config "$PL_CONFIG"
  --out "$out")
if [[ -n "${PL_MODEL_REVISION:-}" ]]; then args+=(--model-revision "$PL_MODEL_REVISION"); fi
if [[ -n "${PL_LIMIT:-}" ]]; then args+=(--limit "$PL_LIMIT"); fi
"${run[@]}" python3 "$SLURM_SUBMIT_DIR/infra/piarena/run_defense.py" "${args[@]}"
tr ' ' '\n' <<< "$PL_PINS" > "$out/pins.txt"
