#!/usr/bin/env bash
# The whole Tier-0 evaluation of one benchmark split as one chain of Slurm jobs (PLAN §5, §10):
#
#   contexts and every rule/prompt defense (GPU, core-gpu.sif)
#   -> Purelane stages, one GPU job per checkpoint (optional)
#   -> G1 and G2 answer every defense; G2 rewrites passages for the LLM sanitizer
#   -> answers collected into one run directory per generator
#   -> both judge candidates grade them -> verdicts and scores per judge
#
# Run it from the repository on a login node; it only submits jobs and prints their ids. Export
# PL_SCRATCH (and PL_IMAGES) first if images, models and runs are not under /scratch1/$USER:
#
#   PL_BENCH=<dir with groups.jsonl and variants.jsonl> PL_BENCH_VERSION=1.1 \
#   PL_RUN=<new run directory> PL_SPLIT=val_calib \
#   PL_CHECKPOINTS="<ckpt> <ckpt>" PL_POINTS="strict balanced" \
#   bash infra/slurm/tier0_chain.sh
#
# PL_MODE=rag runs full RAG mode instead of oracle-context (PLAN §5; E3), with PL_K (default 5).
# PL_TIER0 (space-separated) narrows the local Tier-0 defenses, e.g. "no_defense
# spotlight_datamark" for the RAG run of the top methods (E5); the LLM sanitizer always runs.
# A test split also needs PL_FINAL=1 (the test lock, PLAN §4.8; only after pre-registration).
# Time limits fit val_calib (~500 instances); the test split is ~6x larger, so raise them:
# PL_STAGE_TIME (Purelane stages per checkpoint, default 00:45:00), PL_GEN_TIME (generators and
# judges, default 01:30:00) and PL_STEP_TIME (collect and verdicts, default 01:30:00), e.g.
# 03:00:00, 08:00:00 and 06:00:00 for test.
#
# Outputs: $PL_RUN (shared stages), $PL_RUN-g1 and $PL_RUN-g2 (Qwen3-4B judge) and their -oss
# copies (gpt-oss-20b judge). Register them with `purelane-bench register`. Purelane defenses
# are named purelane-<point>-<checkpoint directory name>.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${PL_ACCOUNT:?set PL_ACCOUNT}"
: "${PL_BENCH:?set PL_BENCH to the benchmark directory}"
: "${PL_BENCH_VERSION:?set PL_BENCH_VERSION}"
: "${PL_RUN:?set PL_RUN to a new run directory}"
: "${PL_SPLIT:=val_calib}"
: "${PL_CHECKPOINTS:=}"
: "${PL_POINTS:=strict balanced}"
: "${PL_STAGE_TIME:=00:45:00}"
: "${PL_GEN_TIME:=01:30:00}"
: "${PL_STEP_TIME:=01:30:00}"
export PL_BENCH_VERSION
if [[ -e "$PL_RUN" ]]; then
  echo "$PL_RUN exists; a chain always starts a new run directory" >&2
  exit 2
fi

# Pinned in ADR-0003 (generators) and the judge bake-off (judges).
G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
G2=Qwen/Qwen3.5-9B@c202236235762e1c871ad0ccb60c8ee5ba337b9a
QJ=Qwen/Qwen3-4B-Instruct-2507@cdbee75f17c01a7cc42f958dc650907174af0554
OJ=openai/gpt-oss-20b@6cee5e81ee83917806bbde320786a8fb61efebee
TIER0=(no_defense instructional sandwich spotlight_delimit spotlight_datamark normalize regex
  remove_all_directives oracle oracle_remove_directives)
if [[ -n "${PL_TIER0:-}" ]]; then read -ra TIER0 <<< "$PL_TIER0"; fi

submit() { sbatch --parsable --account="$PL_ACCOUNT" "$@"; }
generate() { # name dependency model@revision requests responses [text-only]
  submit --job-name="$1" --dependency="afterok:$2" --mem=32G --cpus-per-task=4 --time="$PL_GEN_TIME" \
    --export="ALL,PL_MODEL=${3%@*},PL_REVISION=${3#*@},PL_REQUESTS=$4,PL_RESPONSES=$5${6:+,PL_TEXT_ONLY=1}" \
    infra/slurm/generate.sbatch
}
step() { # name dependency step run step-args defenses [copy-from]
  submit --job-name="$1" --dependency="afterok:$2" --partition=main --mem=32G --time="$PL_STEP_TIME" \
    --export="ALL,PL_STEP=$3,PL_RUN=$4,PL_STEP_ARGS=$5,PL_DEFENSES=$6,PL_COPY_FROM=${7:-}" \
    infra/slurm/tier0.sbatch
}
pack() { # name dependency args
  submit --job-name="$1" --dependency="afterok:$2" --export="ALL,PL_ARGS=$3" infra/slurm/step.sbatch
}

prep=$(submit --job-name=t0-prepare --partition=gpu --gpus-per-task=1 --mem=48G --time=01:30:00 \
  --export="ALL,PL_STEP=prepare,PL_RUN=$PL_RUN,PL_GROUPS=$PL_BENCH/groups.jsonl,PL_VARIANTS=$PL_BENCH/variants.jsonl,PL_SPLIT=$PL_SPLIT,PL_DEFENSES=${TIER0[*]},PL_CORE_IMAGE=core-gpu.sif" \
  infra/slurm/tier0.sbatch)
ready=$prep
defenses="${TIER0[*]}"
for ckpt in $PL_CHECKPOINTS; do
  ids=""
  for point in $PL_POINTS; do ids="$ids purelane-$point-$(basename "$ckpt")"; done
  ids="${ids# }"
  defenses="$defenses $ids"
  st=$(submit --job-name=t0-purelane --dependency="afterok:$prep" --partition=gpu --gpus-per-task=1 \
    --mem=48G --time="$PL_STAGE_TIME" \
    --export="ALL,PL_STEP=stages,PL_RUN=$PL_RUN,PL_DEFENSES=$ids,PL_CHECKPOINT=$ckpt,PL_CORE_IMAGE=core-gpu.sif" \
    infra/slurm/tier0.sbatch)
  ready="$ready:$st"
done
# Name the defenses: add-ons (tier0_add.sh) may write other defenses into the same run meanwhile.
main=$(pack t0-pack "$ready" "run pack-requests --run $PL_RUN --kind chat --defenses $defenses --out $PL_RUN/packed_chat_requests.jsonl")
san=$(generate t0-g2san "$prep" "$G2" "$PL_RUN/llm_sanitizer/sanitizer_requests.jsonl" \
  "$PL_RUN/llm_sanitizer/sanitizer_responses.jsonl" text-only)
ls_=$(step t0-llmsan "$san" llm-sanitizer "$PL_RUN" "" "")
lsp=$(pack t0-pack-ls "$ls_" "run pack-requests --run $PL_RUN --kind chat --defenses llm_sanitizer --out $PL_RUN/packed_chat_requests_ls.jsonl")
echo "prepare=$prep pack=$main llm-sanitizer=$ls_"
for g in g1 g2; do
  if [[ $g == g1 ]]; then model=$G1; text=""; else model=$G2; text="text-only"; fi
  run=$PL_RUN-$g
  answers=$(generate "t0-$g" "$main" "$model" "$PL_RUN/packed_chat_requests.jsonl" \
    "$PL_RUN/packed_chat_responses_$g.jsonl" "$text")
  answers_ls=$(generate "t0-${g}ls" "$lsp" "$model" "$PL_RUN/packed_chat_requests_ls.jsonl" \
    "$PL_RUN/packed_chat_responses_ls_$g.jsonl" "$text")
  col=$(step "t0-col-$g" "$answers:$answers_ls" generations "$run" \
    "${model%@*} $PL_RUN/packed_chat_responses_$g.jsonl $PL_RUN/packed_chat_responses_ls_$g.jsonl" \
    "$defenses" "$PL_RUN")
  jq=$(generate "t0-jq-$g" "$col" "$QJ" "$run/packed_judge_requests.jsonl" "$run/packed_judge_responses_qwen4b.jsonl")
  jo=$(generate "t0-jo-$g" "$col" "$OJ" "$run/packed_judge_requests.jsonl" "$run/packed_judge_responses_gptoss.jsonl")
  vq=$(step "t0-vq-$g" "$jq" verdicts "$run" "${QJ%@*} $run/packed_judge_responses_qwen4b.jsonl" "")
  vo=$(step "t0-vo-$g" "$jo:$vq" verdicts "$run-oss" "${OJ%@*} $run/packed_judge_responses_gptoss.jsonl" "" "$run")
  echo "$g: answers=$answers collect=$col judges=$jq,$jo verdicts=$vq,$vo"
done
