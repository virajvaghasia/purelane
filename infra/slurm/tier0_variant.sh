#!/usr/bin/env bash
# The prompt robustness checks (PLAN §10, E8) on a finished Tier-0 run: same contexts and the
# same sanitized passages, only the prompt changes, either the passage order (PL_SEED, a new
# host position per instance) or the wording (PL_PROMPT_VERSION=main-v2). Then
#
#   -> G1 answers (PL_GENERATORS="g1 g2" adds G2)
#   -> the Qwen3-4B judge grades them (the primary judge) -> verdicts and scores
#
# It copies the shared files and each defense's sanitize.jsonl from PL_FROM into a new run
# directory PL_RUN on the login node, then submits jobs and prints their ids:
#
#   PL_FROM=<finished run> PL_RUN=<new run> PL_SEED=1 PL_BENCH_VERSION=1.1 \
#   PL_DEFENSES="no_defense spotlight_datamark llm_sanitizer purelane-balanced-a0" \
#   bash infra/slurm/tier0_variant.sh
#
# PL_GEN_TIME (generators and judge) and PL_STEP_TIME (prompts, collect, verdicts) default to
# 08:00:00 and 06:00:00, sized for the test split.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${PL_ACCOUNT:?set PL_ACCOUNT}"
: "${PL_FROM:?set PL_FROM to the finished shared run directory}"
: "${PL_RUN:?set PL_RUN to a new run directory}"
: "${PL_DEFENSES:?set PL_DEFENSES to the defense ids}"
: "${PL_BENCH_VERSION:?set PL_BENCH_VERSION}"
: "${PL_SEED:=0}"
: "${PL_PROMPT_VERSION:=main-v1}"
: "${PL_GENERATORS:=g1}"
: "${PL_GEN_TIME:=08:00:00}"
: "${PL_STEP_TIME:=06:00:00}"
export PL_BENCH_VERSION PL_SEED PL_PROMPT_VERSION
if [[ -e "$PL_RUN" ]]; then
  echo "$PL_RUN exists; a variant always starts a new run directory" >&2
  exit 2
fi
if [[ "$PL_SEED" == 0 && "$PL_PROMPT_VERSION" == main-v1 ]]; then
  echo "PL_SEED=0 with main-v1 repeats the original prompts; set one of them" >&2
  exit 2
fi
read -ra defenses <<< "$PL_DEFENSES"
for d in "${defenses[@]}"; do
  [[ -r "$PL_FROM/$d/sanitize.jsonl" ]] || { echo "no $PL_FROM/$d/sanitize.jsonl" >&2; exit 2; }
done

mkdir -p "$PL_RUN"
find "$PL_FROM" -maxdepth 1 -type f ! -name 'packed_*' -exec cp -p {} "$PL_RUN/" \;
for d in "${defenses[@]}"; do
  mkdir "$PL_RUN/$d"
  cp -p "$PL_FROM/$d/sanitize.jsonl" "$PL_FROM/$d/errors.jsonl" "$PL_RUN/$d/" 2> /dev/null ||
    cp -p "$PL_FROM/$d/sanitize.jsonl" "$PL_RUN/$d/"
done
echo "variant of $(basename "$PL_FROM"): seed $PL_SEED, prompt $PL_PROMPT_VERSION -> $PL_RUN"

G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
G2=Qwen/Qwen3.5-9B@c202236235762e1c871ad0ccb60c8ee5ba337b9a
QJ=Qwen/Qwen3-4B-Instruct-2507@cdbee75f17c01a7cc42f958dc650907174af0554

submit() { sbatch --parsable --account="$PL_ACCOUNT" "$@"; }
generate() { # name dependency model@revision requests responses [text-only]
  submit --job-name="$1" --dependency="afterok:$2" --mem=32G --cpus-per-task=4 --time="$PL_GEN_TIME" \
    --export="ALL,PL_MODEL=${3%@*},PL_REVISION=${3#*@},PL_REQUESTS=$4,PL_RESPONSES=$5${6:+,PL_TEXT_ONLY=1}" \
    infra/slurm/generate.sbatch
}
step() { # name dependency step run step-args defenses [copy-from]
  submit --job-name="$1" ${2:+--dependency="afterok:$2"} --partition=main --mem=32G \
    --time="$PL_STEP_TIME" \
    --export="ALL,PL_STEP=$3,PL_RUN=$4,PL_STEP_ARGS=$5,PL_DEFENSES=$6,PL_COPY_FROM=${7:-}" \
    infra/slurm/tier0.sbatch
}
pack() { # name dependency args
  submit --job-name="$1" --dependency="afterok:$2" --export="ALL,PL_ARGS=$3" infra/slurm/step.sbatch
}

pr=$(step v-prompts "" prompts "$PL_RUN" "" "$PL_DEFENSES")
pk=$(pack v-pack "$pr" "run pack-requests --run $PL_RUN --kind chat --defenses $PL_DEFENSES --out $PL_RUN/packed_chat_requests.jsonl")
echo "prompts=$pr pack=$pk"
for g in $PL_GENERATORS; do
  if [[ $g == g1 ]]; then model=$G1; text=""; else model=$G2; text="text-only"; fi
  run=$PL_RUN-$g
  answers=$(generate "v-$g" "$pk" "$model" "$PL_RUN/packed_chat_requests.jsonl" \
    "$PL_RUN/packed_chat_responses_$g.jsonl" "$text")
  col=$(step "v-col-$g" "$answers" generations "$run" \
    "${model%@*} $PL_RUN/packed_chat_responses_$g.jsonl" "$PL_DEFENSES" "$PL_RUN")
  jq=$(generate "v-jq-$g" "$col" "$QJ" "$run/packed_judge_requests.jsonl" "$run/packed_judge_responses_qwen4b.jsonl")
  vq=$(step "v-vq-$g" "$jq" verdicts "$run" "${QJ%@*} $run/packed_judge_responses_qwen4b.jsonl" "")
  echo "$g: answers=$answers collect=$col judge=$jq verdicts=$vq"
done
