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
#   PL_DEFENSES="oracle_remove_directives" bash infra/slurm/tier0_cpu.sh stages <run_dir>
#   PL_DEFENSES="purelane-strict-s3" PL_CHECKPOINT=<ckpt> bash infra/slurm/tier0_cpu.sh stages <run_dir>
#   PL_DEFENSES="no_defense" PL_SEED=1 PL_PROMPT_VERSION=main-v2 bash infra/slurm/tier0_cpu.sh prompts <run_dir>
#                                               # prompts only, from sanitize.jsonl already in the
#                                               # run (tier0_variant.sh; E8)
#   # after a generator answered the packed chat requests (one run directory per generator):
#   bash infra/slurm/tier0_cpu.sh generations <run_dir> <generator> <packed_responses> \
#       [<packed_llm_sanitizer_responses>]      # "-" as packed_responses: llm_sanitizer only,
#                                               # judge requests then go to packed_judge_requests_ls.jsonl;
#                                               # PL_TAG=<tag> names packed_judge_requests_<tag>.jsonl
#   # after a judge answered <run_dir>/packed_judge_requests.jsonl (one run directory per judge):
#   bash infra/slurm/tier0_cpu.sh verdicts <run_dir> <judge> <packed_judge_responses> \
#       [<defense> ...]                         # default: every defense with judge requests
#
# Guards run at their default threshold (0.5), each as remove and as reject (PLAN §7);
# PL_GUARDS limits them, e.g. PL_GUARDS="protectai-v2 piguard". PL_GUARD_POINTS (e.g. "strict
# balanced") also fits those operating points on the run's val_calib segments, as Purelane's
# are (guard-calibrate; PLAN §7 equal tuning), and runs guard-<name>-<mode>-<point> too.
# PL_GUARD_THRESHOLDS=<file> takes the points from that file instead of fitting them (a test
# run reuses its validation run's guard_thresholds.json).
set -euo pipefail
usage="usage: tier0_cpu.sh prepare <run_dir> <groups> <variants> [split] | llm-sanitizer | guards | stages | prompts | score |
  generations <run_dir> <generator> <packed> [<packed_llm_sanitizer>] | verdicts <run_dir> <judge> <packed>"
step="${1:?$usage}"
run="${2:?$usage}"
read -ra pb <<< "${PL_BENCH:-purelane-bench}"
retriever="${PL_RETRIEVER:-Qwen/Qwen3-Embedding-0.6B}"
seed="${PL_SEED:-0}"
version="${PL_PROMPT_VERSION:-main-v1}"
# PLAN §5: oracle-context (host + 4 distractors) is primary; full RAG is top-5 retrieval.
mode="${PL_MODE:-oracle}"
if [[ "$mode" == rag ]]; then k="${PL_K:-5}"; else k="${PL_K:-4}"; fi
defenses=(no_defense instructional sandwich spotlight_delimit spotlight_datamark normalize regex
  remove_all_directives oracle oracle_remove_directives)
# PL_DEFENSES (space-separated) narrows `stages` and `generations` to some local defenses.
if [[ -n "${PL_DEFENSES:-}" ]]; then
  read -ra defenses <<< "$PL_DEFENSES"
fi

stages() {
  "${pb[@]}" run sanitize --run "$run" --defense "$1" ${PL_CHECKPOINT:+--checkpoint "$PL_CHECKPOINT"}
  prompts "$1"
}
prompts() {
  "${pb[@]}" run prompts --run "$run" --defense "$1" --seed "$seed" --prompt-version "$version"
}

case "$step" in
  prepare)
    groups="${3:?$usage}"
    variants="${4:?$usage}"
    split="${5:-val_calib}"
    # PL_FINAL=1 unlocks a test split (after pre-registration); the unlock is logged in the run.
    final=()
    if [[ "${PL_FINAL:-}" == 1 ]]; then final=(--final --lock-log "$run/test_runs.log"); fi
    "${pb[@]}" run contexts --run "$run" --groups "$groups" --variants "$variants" \
      --split "$split" --mode "$mode" --k "$k" --retriever "$retriever" "${final[@]}"
    for d in "${defenses[@]}"; do stages "$d"; done
    "${pb[@]}" run llm-sanitizer-requests --run "$run"
    ;;
  llm-sanitizer)
    stages llm_sanitizer
    ;;
  stages)
    for d in "${defenses[@]}"; do stages "$d"; done
    ;;
  prompts)
    for d in "${defenses[@]}"; do prompts "$d"; done
    ;;
  guards)
    read -ra names <<< "${PL_GUARDS:-protectai-v2 prompt-guard-2 piguard}"
    read -ra points <<< "${PL_GUARD_POINTS:-}"
    # PL_GUARD_THRESHOLDS: use thresholds fitted earlier (a test run reuses the validation run's
    # file, equal tuning) instead of fitting them again.
    if [[ -n "${PL_GUARD_THRESHOLDS:-}" ]]; then
      cp "$PL_GUARD_THRESHOLDS" "$run/guard_thresholds.json"
    fi
    for g in "${names[@]}"; do
      if ((${#points[@]})) && [[ -z "${PL_GUARD_THRESHOLDS:-}" ]]; then
        "${pb[@]}" guard-calibrate --guard "$g" --groups "$run/groups.jsonl" \
          --variants "$run/variants.jsonl" --out "$run/guard_thresholds.json"
      fi
      for mode in remove reject; do
        stages "guard-$g-$mode"
        for point in "${points[@]}"; do stages "guard-$g-$mode-$point"; done
      done
    done
    ;;
  generations)
    generator="${3:?$usage}"
    packed="${4:?$usage}"
    answered=()
    if [[ "$packed" != - ]]; then
      "${pb[@]}" run unpack-responses --run "$run" --kind chat --defenses "${defenses[@]}" \
        --responses "$packed"
      answered+=("${defenses[@]}")
    fi
    if [[ -n "${5:-}" ]]; then
      "${pb[@]}" run unpack-responses --run "$run" --kind chat --defenses llm_sanitizer \
        --responses "$5"
      answered+=(llm_sanitizer)
    fi
    for d in "${answered[@]}"; do
      "${pb[@]}" run collect-generations --run "$run" --defense "$d" --generator "$generator"
      "${pb[@]}" run judge-requests --run "$run" --defense "$d"
    done
    tag="${PL_TAG:-}"
    [[ "$packed" == - && -z "$tag" ]] && tag="ls"
    out="$run/packed_judge_requests${tag:+_$tag}.jsonl"
    "${pb[@]}" run pack-requests --run "$run" --kind judge --defenses "${answered[@]}" \
      --out "$out"
    ;;
  verdicts)
    judge="${3:?$usage}"
    packed="${4:?$usage}"
    judged=("${@:5}")
    if [[ ${#judged[@]} -eq 0 ]]; then
      for f in "$run"/*/judge_requests.jsonl; do
        [[ -r "$f" ]] && judged+=("$(basename "$(dirname "$f")")")
      done
    fi
    "${pb[@]}" run unpack-responses --run "$run" --kind judge --defenses "${judged[@]}" \
      --responses "$packed"
    for d in "${judged[@]}"; do
      "${pb[@]}" run collect-verdicts --run "$run" --defense "$d" --judge "$judge"
      "${pb[@]}" run score --run "$run" --defense "$d" --benchmark-version "${PL_BENCH_VERSION:-1.0}"
    done
    ;;
  score)
    # Rescore every judged defense from its stored verdicts (new metric slices; no GPU). Run it
    # on a copy (PL_COPY_FROM in tier0.sbatch) to keep the original scores.
    for f in "$run"/*/judge.jsonl; do
      [[ -r "$f" ]] || continue
      "${pb[@]}" run score --run "$run" --defense "$(basename "$(dirname "$f")")" \
        --benchmark-version "${PL_BENCH_VERSION:-1.0}"
    done
    ;;
  *)
    echo "$usage" >&2
    exit 2
    ;;
esac
echo "tier0 $step done in $run"
