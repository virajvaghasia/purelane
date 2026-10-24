#!/usr/bin/env bash
# Split a chat-requests JSONL into shards and submit one generate.sbatch job per shard.
#
# Short jobs start sooner: Slurm's backfill scheduler fits them into gaps that a 4-hour job
# never gets (docs/carc.md, Oct 6), and shards on different nodes run in parallel. Each job
# resumes from its own responses file, so a shard that times out is simply resubmitted.
#
#   cd ~/purelane
#   PL_MODEL=google/gemma-4-31B-it PL_REVISION=<pin> PL_MAIL=<netid>@usc.edu \
#     bash infra/slurm/submit_shards.sh /scratch1/$USER/purelane/runs/d/label_requests.jsonl \
#       /scratch1/$USER/purelane/runs/d/label 8 --gpus-per-task=2 --time=01:15:00
#   # when all are done:
#   cat /scratch1/$USER/purelane/runs/d/label/responses_*.jsonl > .../label_responses.jsonl
#
# Extra arguments go to sbatch. PL_TEXT_ONLY, PL_TP, PL_MAX_LEN and PL_DTYPE pass through.
set -euo pipefail
requests="${1:?usage: submit_shards.sh <requests.jsonl> <out_dir> <n_shards> [sbatch args...]}"
out="${2:?usage: submit_shards.sh <requests.jsonl> <out_dir> <n_shards> [sbatch args...]}"
n="${3:?usage: submit_shards.sh <requests.jsonl> <out_dir> <n_shards> [sbatch args...]}"
shift 3
: "${PL_MODEL:?set PL_MODEL}"
: "${PL_REVISION:?set PL_REVISION}"
account="${PL_ACCOUNT:?set PL_ACCOUNT to the Slurm account}"
mail=()
# The job itself emails a detailed report at the end (common.sh, PL_MAIL); Slurm's own mail is
# the backup for a job killed before it can. PL_PURPOSE and PL_NEXT pass through to the jobs.
if [[ -n "${PL_MAIL:-}" ]]; then mail=("--mail-type=FAIL,TIME_LIMIT" "--mail-user=${PL_MAIL}"); fi

mkdir -p "$out"
total=$(wc -l < "$requests")
per=$(( (total + n - 1) / n ))
# Shards are line-aligned and numbered 00, 01, ...; existing shard files are reused so a
# resubmission never reshuffles requests between shards.
if ! compgen -G "$out/shard_*.jsonl" > /dev/null; then
  split -d -a 2 -l "$per" --additional-suffix=.jsonl "$requests" "$out/shard_"
fi
name="$(basename "$out")"
for shard in "$out"/shard_*.jsonl; do
  i="${shard##*/shard_}"
  i="${i%.jsonl}"
  sbatch --account="$account" --job-name="pl-${name}-${i}" "${mail[@]}" \
    --output="$out/slurm-%j.out" "$@" \
    --export="ALL,PL_MODEL=${PL_MODEL},PL_REVISION=${PL_REVISION},PL_REQUESTS=${shard},PL_RESPONSES=${out}/responses_${i}.jsonl" \
    infra/slurm/generate.sbatch
done
echo "$total requests in $(compgen -G "$out/shard_*.jsonl" | wc -l) shards under $out"
