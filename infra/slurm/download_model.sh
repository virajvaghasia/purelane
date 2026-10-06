#!/usr/bin/env bash
# Download one pinned model into $HF_HOME on the transfer node (compute nodes have no internet).
# Only safetensors, JSON, tokenizer and chat-template files are fetched, never pickles or code.
#   ssh <netid>@hpc-transfer1.usc.edu
#   cd <repo> && bash infra/slurm/download_model.sh google/gemma-4-31B-it <pinned commit>
# Gated models (Llama 3.1, Prompt Guard 2) need `hf auth login` on the transfer node first.
set -euo pipefail
repo="${1:?usage: download_model.sh <repo_id> <40-character revision>}"
revision="${2:?usage: download_model.sh <repo_id> <40-character revision>}"
if [[ ! "$revision" =~ ^[0-9a-f]{40}$ ]]; then
  echo "revision must be the full 40-character commit pinned in ADR-0003" >&2
  exit 2
fi
export PL_SCRATCH="${PL_SCRATCH:-/scratch1/${USER}/purelane}"
export HF_HOME="${PL_SCRATCH}/hf"
mkdir -p "$HF_HOME"
if command -v hf >/dev/null 2>&1; then hf_cmd=(hf); else hf_cmd=(uvx --from huggingface_hub hf); fi
include=()
for pattern in "*.safetensors" "*.json" "tokenizer*" "*.model" "*.jinja"; do
  include+=(--include "$pattern")
done
"${hf_cmd[@]}" download "$repo" --revision "$revision" "${include[@]}"
echo "downloaded $repo@$revision into $HF_HOME"
