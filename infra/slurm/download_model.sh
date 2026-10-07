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
# `hf auth login` saves the token under the default ~/.cache/huggingface, not under the HF_HOME
# set above; without this, gated downloads fail with "requires approval" (Llama 3.1, Oct 6).
export HF_TOKEN_PATH="${HF_TOKEN_PATH:-${HOME}/.cache/huggingface/token}"
mkdir -p "$HF_HOME"
# CARC has no uvx; the setup venv on scratch provides hf there.
if command -v hf >/dev/null 2>&1; then
  hf_cmd=(hf)
elif [[ -x "${PL_SCRATCH}/hfvenv/bin/hf" ]]; then
  hf_cmd=("${PL_SCRATCH}/hfvenv/bin/hf")
else
  hf_cmd=(uvx --from huggingface_hub hf)
fi
include=()
for pattern in "*.safetensors" "*.json" "tokenizer*" "*.model" "*.jinja"; do
  include+=(--include "$pattern")
done
# original/ holds Meta's consolidated .pth checkpoint and its tokenizer, which vLLM never reads.
"${hf_cmd[@]}" download "$repo" --revision "$revision" "${include[@]}" --exclude "original/*"
echo "downloaded $repo@$revision into $HF_HOME"
