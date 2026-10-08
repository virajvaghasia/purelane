#!/usr/bin/env bash
# Tier-0 CPU stages for E2 (PLAN §5, §7, §10): oracle contexts (host + 4 distractors from the
# Qwen3-Embedding index), then sanitize and prompts for every local Tier-0 defense, plus the
# zero-shot LLM sanitizer's G2 requests. The chat requests it writes go to generate.sbatch.
# Runs inside core.sif (tier0.sbatch) on CARC; PL_BENCH="uv run purelane-bench" runs it locally.
#
#   bash infra/slurm/tier0_cpu.sh prepare <run_dir> <groups.jsonl> <variants.jsonl> [split]
#   # G2 answers <run_dir>/llm_sanitizer/sanitizer_requests.jsonl into sanitizer_responses.jsonl
#   bash infra/slurm/tier0_cpu.sh llm-sanitizer <run_dir>
#   bash infra/slurm/tier0_cpu.sh guards <run_dir>          # classifiers in $HF_HOME
#
# Guards run on CPU at their default threshold (0.5), each as remove and as reject (PLAN §7);
# PL_GUARDS limits them, e.g. PL_GUARDS="protectai-v2 piguard".
set -euo pipefail
usage="usage: tier0_cpu.sh prepare <run_dir> <groups> <variants> [split] | llm-sanitizer | guards"
step="${1:?$usage}"
run="${2:?$usage}"
read -ra pb <<< "${PL_BENCH:-purelane-bench}"
retriever="${PL_RETRIEVER:-Qwen/Qwen3-Embedding-0.6B}"
seed="${PL_SEED:-0}"
defenses=(no_defense instructional sandwich spotlight_delimit spotlight_datamark normalize regex
  remove_all_directives oracle)

stages() {
  "${pb[@]}" run sanitize --run "$run" --defense "$1"
  "${pb[@]}" run prompts --run "$run" --defense "$1" --seed "$seed"
}

case "$step" in
  prepare)
    groups="${3:?$usage}"
    variants="${4:?$usage}"
    split="${5:-val_calib}"
    "${pb[@]}" run contexts --run "$run" --groups "$groups" --variants "$variants" \
      --split "$split" --mode oracle --k 4 --retriever "$retriever"
    for d in "${defenses[@]}"; do stages "$d"; done
    "${pb[@]}" run llm-sanitizer-requests --run "$run"
    ;;
  llm-sanitizer)
    stages llm_sanitizer
    ;;
  guards)
    read -ra names <<< "${PL_GUARDS:-protectai-v2 prompt-guard-2 piguard}"
    for g in "${names[@]}"; do
      for mode in remove reject; do stages "guard-$g-$mode"; done
    done
    ;;
  *)
    echo "$usage" >&2
    exit 2
    ;;
esac
echo "tier0 $step done: chat requests under $run/<defense>/chat_requests.jsonl"
