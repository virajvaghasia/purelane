# Running GPU jobs on Kaggle (ADR-0009)

CARC has no GPU account for us yet, so model jobs (generation, the judge, D's labeling and
QA) run on Kaggle as **private script kernels**. Nothing is public: datasets and kernels are
private by default.

## One-time setup (each member)

1. Create a Kaggle account. Kaggle may ask you to verify a phone number before it lets
   notebooks use a GPU or the internet.
2. Install and log in to the CLI on your laptop:
   ```bash
   uvx kaggle auth login        # opens a browser; or put a token in ~/.kaggle/access_token
   ```
3. For gated models (Llama 3.1, Prompt Guard 2) only: in any Kaggle notebook editor, open
   **Add-ons -> Secrets** and add your Hugging Face token with the label `HF_TOKEN`. Never
   paste the token into the repo or a chat.

## Running a job

```bash
# 1. Build the requests locally (see docs/pipeline.md)
purelane-bench run prompts --run runs/val-g1 --defense regex

# 2. Package them (NvidiaTeslaT4 = fp16 on two T4s; Kaggle ignored the L4 shape on Oct 5)
python infra/kaggle/prepare.py --username <kaggle-user> --job pl-gen-g1-regex \
    --model meta-llama/Llama-3.1-8B-Instruct \
    --revision 0e9e39f249a16976918f6564b8830bc894c89659 \
    --requests runs/val-g1/regex/chat_requests.jsonl --accelerator NvidiaTeslaT4

# 3. Upload the data (private) and start the job
uvx kaggle datasets create -p kaggle-jobs/pl-gen-g1-regex-data
uvx kaggle kernels push -p kaggle-jobs/pl-gen-g1-regex-kernel

# 4. Check on it, then download the results next to the requests
uvx kaggle kernels status <kaggle-user>/pl-gen-g1-regex
uvx kaggle kernels output <kaggle-user>/pl-gen-g1-regex -p runs/val-g1/regex/

# 5. Continue the pipeline
purelane-bench run collect-generations --run runs/val-g1 --defense regex \
    --generator meta-llama/Llama-3.1-8B-Instruct
```

For a gated model, open the kernel once on kaggle.com after the first push, attach the
`HF_TOKEN` secret under **Add-ons -> Secrets**, and run it again.
Every `kaggle kernels push` creates a new version **without** the secret (seen Oct 7), so a
gated job needs the secret re-attached in the editor after each push; for a rerun with new
data, version the dataset and use **Save Version -> Save & Run All** in the editor instead.

## Running a PIArena baseline

```bash
python infra/kaggle/prepare.py --username <kaggle-user> --job pl-pisan-val \
    --piarena pisanitizer --contexts runs/val-g1/contexts.jsonl \
    --revision 43eb6ffa31d6669e95a58391cc4944b8b2ab50ec      # the defense's model commit
uvx kaggle datasets create -p kaggle-jobs/pl-pisan-val-data
uvx kaggle kernels push -p kaggle-jobs/pl-pisan-val-kernel
uvx kaggle kernels output <kaggle-user>/pl-pisan-val -p runs/val-g1/
purelane-bench run sanitize --run runs/val-g1 --defense piarena-pisanitizer
```

The job installs `piarena.lock` (hashed part with `--require-hashes`, PIArena's git commit with
`--no-deps`) and runs `infra/piarena/run_defense.py`. `--config '{"threshold": 0.01}'` passes a
defense config; `--limit N` runs only the first N passages.

## What runs on Kaggle

`kaggle_run.py` installs uv, creates a Python 3.12 environment, installs `infra/envs/gen.lock`
with every hash checked, prints `nvidia-smi`, and runs `infra/gen/chat.py` (or, for a PIArena
job, `infra/piarena/run_defense.py`). The outputs are
`chat_responses.jsonl` and `run_meta.json` (GPU, dtype, tensor-parallel size, vLLM version).
Keep runs from different GPUs or precisions in separate tables (PLAN §5).

## Budget

About 30 GPU-hours per week per account. Note each job's runtime in the run directory and check
weekly usage on your Kaggle profile.
