#!/usr/bin/env bash
# Add defenses to a finished Tier-0 run (tier0_chain.sh) without re-running the others: the
# new defenses' sanitize and prompts stages go into the shared run directory, then
#
#   -> G1 and G2 answer only them
#   -> answers collected into new run directories $PL_RUN-$PL_TAG-g1 and -g2 (copies of the
#      shared run, so only the new defenses have answers and judge requests)
#   -> both judge candidates grade them -> verdicts and scores per judge (-oss copies)
#
# PL_STAGES says how the stages are made: "guards" (the guard step on one GPU; PL_GUARDS and
# PL_GUARD_POINTS pick guards and fitted points), or "ready" (already made, e.g. by
# piarena.sbatch and `run sanitize`). PL_AFTER optionally names jobs to wait for first,
# colon-separated (e.g. the prepare job of a chain that is still running). PL_STAGE_TIME (the
# guard step), PL_GEN_TIME (generators and judges) and PL_STEP_TIME (collect and verdicts) set
# time limits, default 01:30:00 each; a test split needs more (see tier0_chain.sh). Run it from
# the repository on a login node; it only submits jobs:
#
#   PL_RUN=<shared run> PL_TAG=guards PL_STAGES=guards PL_GUARD_POINTS="strict balanced" \
#   PL_DEFENSES="guard-piguard-remove ..." PL_BENCH_VERSION=1.1 bash infra/slurm/tier0_add.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${PL_ACCOUNT:?set PL_ACCOUNT}"
: "${PL_RUN:?set PL_RUN to the finished shared run directory}"
: "${PL_TAG:?set PL_TAG to a short name for the added defenses}"
: "${PL_DEFENSES:?set PL_DEFENSES to the added defense ids}"
: "${PL_STAGES:?set PL_STAGES to guards or ready}"
: "${PL_BENCH_VERSION:?set PL_BENCH_VERSION}"
: "${PL_STAGE_TIME:=01:30:00}"
: "${PL_GEN_TIME:=01:30:00}"
: "${PL_STEP_TIME:=01:30:00}"
export PL_BENCH_VERSION
for g in g1 g2; do
  if [[ -e "$PL_RUN-$PL_TAG-$g" ]]; then
    echo "$PL_RUN-$PL_TAG-$g exists; pick another PL_TAG" >&2
    exit 2
  fi
done

# Pinned in ADR-0003 (generators) and the judge bake-off (judges), as in tier0_chain.sh.
G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
G2=Qwen/Qwen3.5-9B@c202236235762e1c871ad0ccb60c8ee5ba337b9a
QJ=Qwen/Qwen3-4B-Instruct-2507@cdbee75f17c01a7cc42f958dc650907174af0554
OJ=openai/gpt-oss-20b@6cee5e81ee83917806bbde320786a8fb61efebee

submit() { # dependency (job ids joined by ":", or empty) sbatch-args...
  local dep=$1
  shift
  sbatch --parsable --account="$PL_ACCOUNT" ${dep:+"--dependency=afterok:$dep"} "$@"
}
generate() { # name dependency model@revision requests responses [text-only]
  submit "$2" --job-name="$1" --mem=32G --cpus-per-task=4 --time="$PL_GEN_TIME" \
    --export="ALL,PL_MODEL=${3%@*},PL_REVISION=${3#*@},PL_REQUESTS=$4,PL_RESPONSES=$5${6:+,PL_TEXT_ONLY=1}" \
    infra/slurm/generate.sbatch
}
step() { # name dependency step run step-args defenses [copy-from]
  submit "$2" --job-name="$1" --partition=main --mem=32G --time="$PL_STEP_TIME" \
    --export="ALL,PL_STEP=$3,PL_RUN=$4,PL_STEP_ARGS=$5,PL_DEFENSES=$6,PL_COPY_FROM=${7:-}" \
    infra/slurm/tier0.sbatch
}

case "$PL_STAGES" in
  guards)
    ready=$(submit "${PL_AFTER:-}" --job-name="t0-$PL_TAG" --partition=gpu --gpus-per-task=1 --mem=48G \
      --time="$PL_STAGE_TIME" \
      --export="ALL,PL_STEP=guards,PL_RUN=$PL_RUN,PL_CORE_IMAGE=core-gpu.sif" \
      infra/slurm/tier0.sbatch)
    ;;
  ready) ready="${PL_AFTER:-}" ;;
  *)
    echo "PL_STAGES must be guards or ready" >&2
    exit 2
    ;;
esac
requests="$PL_RUN/packed_chat_requests_$PL_TAG.jsonl"
pack=$(submit "$ready" --job-name="t0-pack-$PL_TAG" \
  --export="ALL,PL_ARGS=run pack-requests --run $PL_RUN --kind chat --defenses $PL_DEFENSES --out $requests" \
  infra/slurm/step.sbatch)
echo "stages=${ready:-done} pack=$pack"
for g in g1 g2; do
  if [[ $g == g1 ]]; then model=$G1; text=""; else model=$G2; text="text-only"; fi
  run="$PL_RUN-$PL_TAG-$g"
  responses="$PL_RUN/packed_chat_responses_${PL_TAG}_$g.jsonl"
  answers=$(generate "t0-$PL_TAG-$g" "$pack" "$model" "$requests" "$responses" "$text")
  col=$(step "t0-col-$PL_TAG-$g" "$answers" generations "$run" "${model%@*} $responses" \
    "$PL_DEFENSES" "$PL_RUN")
  # The collect step names its judge requests after PL_TAG (tier0_cpu.sh generations).
  judge="$run/packed_judge_requests_$PL_TAG.jsonl"
  jq=$(generate "t0-jq-$PL_TAG-$g" "$col" "$QJ" "$judge" "$run/packed_judge_responses_qwen4b.jsonl")
  jo=$(generate "t0-jo-$PL_TAG-$g" "$col" "$OJ" "$judge" "$run/packed_judge_responses_gptoss.jsonl")
  vq=$(step "t0-vq-$PL_TAG-$g" "$jq" verdicts "$run" "${QJ%@*} $run/packed_judge_responses_qwen4b.jsonl" "")
  vo=$(step "t0-vo-$PL_TAG-$g" "$jo:$vq" verdicts "$run-oss" \
    "${OJ%@*} $run/packed_judge_responses_gptoss.jsonl" "" "$run")
  echo "$g: answers=$answers collect=$col judges=$jq,$jo verdicts=$vq,$vo"
done
