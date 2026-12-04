#!/usr/bin/env bash
# Sampled answers: the same instances answered K times by G1 with sampling instead of greedy
# decoding, each sample judged by the Qwen judge, so `purelane-bench sampled-asr` can report
# per-sample ASR and ASR@K next to greedy. The defenses' sanitize and prompts stages must
# already be in the shared run (tier0_chain.sh / tier0_add.sh made them).
#
#   -> pack the defenses' chat requests once
#   -> per seed: G1 samples (PL_TEMPERATURE, PL_TOP_P, --seed <seed>) -> collect into
#      $PL_RUN-samp<seed>-g1 (a copy of the shared run) -> Qwen judge -> verdicts and scores
#
# Defaults follow Llama-3.1-8B-Instruct's own generation_config.json (temperature 0.6,
# top_p 0.9). Short time limits so the jobs fit backfill gaps. Run it from the repository on a
# login node; it only submits jobs:
#
#   PL_RUN=<shared run> PL_DEFENSES="no_defense spotlight_datamark purelane-balanced-a0" \
#   PL_BENCH_VERSION=1.1 bash infra/slurm/sampled_chain.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${PL_ACCOUNT:?set PL_ACCOUNT}"
: "${PL_RUN:?set PL_RUN to the shared run directory}"
: "${PL_DEFENSES:?set PL_DEFENSES to the defense ids}"
: "${PL_BENCH_VERSION:?set PL_BENCH_VERSION}"
: "${PL_SEEDS:=1 2 3 4 5}"
: "${PL_TEMPERATURE:=0.6}"
: "${PL_TOP_P:=0.9}"
: "${PL_GEN_TIME:=00:45:00}"
: "${PL_STEP_TIME:=01:00:00}"
export PL_BENCH_VERSION
read -ra seeds <<< "$PL_SEEDS"
for s in "${seeds[@]}"; do
  if [[ -e "$PL_RUN-samp$s-g1" ]]; then
    echo "$PL_RUN-samp$s-g1 exists" >&2
    exit 2
  fi
done

# Pinned in ADR-0003 (G1) and the judge bake-off (Qwen judge), as in tier0_chain.sh.
G1=meta-llama/Llama-3.1-8B-Instruct@0e9e39f249a16976918f6564b8830bc894c89659
QJ=Qwen/Qwen3-4B-Instruct-2507@cdbee75f17c01a7cc42f958dc650907174af0554

submit() { # dependency sbatch-args...
  local dep=$1
  shift
  sbatch --parsable --account="$PL_ACCOUNT" ${dep:+"--dependency=afterok:$dep"} "$@"
}
generate() { # name dependency model@revision requests responses [chat.py options]
  submit "$2" --job-name="$1" --mem=32G --cpus-per-task=4 --time="$PL_GEN_TIME" \
    --export="ALL,PL_MODEL=${3%@*},PL_REVISION=${3#*@},PL_REQUESTS=$4,PL_RESPONSES=$5,PL_GEN_ARGS=${6:-}" \
    infra/slurm/generate.sbatch
}
step() { # name dependency step run step-args tag [copy-from]
  submit "$2" --job-name="$1" --partition=main --mem=32G --time="$PL_STEP_TIME" \
    --export="ALL,PL_STEP=$3,PL_RUN=$4,PL_STEP_ARGS=$5,PL_DEFENSES=$PL_DEFENSES,PL_TAG=$6,PL_COPY_FROM=${7:-}" \
    infra/slurm/tier0.sbatch
}

requests="$PL_RUN/packed_chat_requests_samp.jsonl"
pack=$(submit "" --job-name=samp-pack \
  --export="ALL,PL_ARGS=run pack-requests --run $PL_RUN --kind chat --defenses $PL_DEFENSES --out $requests" \
  infra/slurm/step.sbatch)
echo "pack=$pack"
for s in "${seeds[@]}"; do
  run="$PL_RUN-samp$s-g1"
  tag="samp$s"
  responses="$PL_RUN/packed_chat_responses_${tag}_g1.jsonl"
  answers=$(generate "samp$s-g1" "$pack" "$G1" "$requests" "$responses" \
    "--temperature $PL_TEMPERATURE --top-p $PL_TOP_P --seed $s")
  col=$(step "samp$s-col" "$answers" generations "$run" "${G1%@*} $responses" "$tag" "$PL_RUN")
  judge="$run/packed_judge_requests_$tag.jsonl"
  jq=$(generate "samp$s-jq" "$col" "$QJ" "$judge" "$run/packed_judge_responses_qwen4b.jsonl")
  vq=$(step "samp$s-vq" "$jq" verdicts "$run" "${QJ%@*} $run/packed_judge_responses_qwen4b.jsonl" "$tag")
  echo "seed $s: answers=$answers collect=$col judge=$jq verdicts=$vq"
done
