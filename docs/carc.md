# CARC guide

> **Status:** the class compute allocation has been active since Oct 6. CARC is the only compute
> platform for every model run ([ADR-0014](adr/0014-carc-only-compute.md)).

How the project uses USC CARC Discovery (PLAN §14).

## Week-0 check (every member)

1. **Portal:** hpcaccount.usc.edu → class project → Allocations. Look for a Discovery
   **compute** allocation next to the storage one.
2. **Terminal:** either CARC OnDemand (**https://ondemand.carc.usc.edu/**, then Clusters ->
   Discovery shell; easiest) or SSH. Both need the USC VPN or USC Secure Wireless, and Duo.

   ```bash
   ssh <netid>@discovery.usc.edu      # Duo; if SSH times out off campus, use the USC VPN
   myaccount      # accounts, SU limit / used / remaining, allowed partitions
   myquota        # storage
   noderes -p gpu
   salloc -p debug --account=<acct> --ntasks=1 --gpus-per-task=1 --time=00:10:00
   nvidia-smi ; exit ; jobhist
   ```

- **OK:** an account with SUs, and `gpu` among its allowed partitions.
- **Problem:** "Invalid account or account/partition combination", or no SU line at all. Email
  the reviewer by **Oct 5**.

The storage allocation (ProjectStorage2 for classes, 1 TB) is shared by the whole class. Class
**compute** is a separate allocation (at most 600k SU, also shared by the class).

## Storage

| Location | Size | Backups | Use for |
|---|---|---|---|
| `/scratch1/$USER` | 10 TB | No; purged when the filesystem is over 80% full | Models, caches, checkpoints |
| `$HOME` | 100 GB | Two-week snapshots (partial) | Environments built from lockfiles |
| `/project2/<account>/purelane/` (historical name, ADR-0026) | Keep under 20 GB of the class's 1 TB | Two-week snapshots (partial) | Final data and results only |

Nothing irreplaceable lives only on `/scratch1`: it is also in git or on Hugging Face.

## Downloads

Compute nodes have no internet, so everything is downloaded before a job runs. Large
downloads (models, datasets) go on the transfer node **`hpc-transfer1.usc.edu`** or the
OnDemand Data Transfer shell; login nodes are limited to 4 cores and 32 GB, so keep only small
fetches there. Globus is CARC's tool for very large transfers, and OnDemand's browser upload and
download are for small files only (scripts, logs). Details: [CARC reference](carc_reference.md).

## Rules from CARC's guides (checked Oct 4)

- Login nodes (`discovery1`, ...) are for small commands. CARC terminates coding agents or
  heavy processes there; request a compute node.
- `debug` partition: at most 1 hour, 4 GPUs. `gpu` partition: at most 48 hours.
- Discovery's GPU types: L40S, A100 (40 or 80 GB), A40, V100 and P100. Prefer `l40s`, `a40` or
  `a100`; V100 and P100 are older (the P100 cannot run our vLLM version).
- **Coding agents** (Claude Code, Codex) may run only on a compute node and from `/scratch` or
  `/project`, never on a login node or from `/home`; CARC's harness is pre-installed. The agent
  sends file contents and command output to its provider, so never point one at raw Enron mail
  (PII) or unreleased benchmark data. The project does not need agents on CARC.
- `squeue --me` lists your jobs, `jobinfo <id>` shows a finished job's efficiency, `cds` jumps
  to `/scratch1/$USER`.

## Slurm

- **Request shape:**

  ```bash
  #SBATCH --partition=gpu
  #SBATCH --gpus-per-task=1             # 2 for Gemma 4 31B (split across both)
  #SBATCH --constraint=a100|a40|l40s    # any 40 GB+ card: one type alone waits far longer
  #SBATCH --account=<acct>
  #SBATCH --time=04:00:00               # our limit: 4 h per job (CARC allows 48 h on gpu)
  ```

- **Job names:** `pl-<stage>`, for example `pl-generate` or `pl-train`.
- Use the `debug` partition for smoke tests and job arrays for sweeps.
- Every job checkpoints and can resume.
- Templates live in `infra/slurm/`:
  - `common.sh`: shared environment setup (scratch paths, caches, offline flags);
  - `smoke.sbatch`: a debug-partition GPU smoke test;
  - `generate.sbatch`: vLLM generation for one stage;
  - `train_array.sbatch`: a job array for training seeds or sweep points.
- Container definitions live in `infra/apptainer/` (`core.def`, `core-gpu.def`, `gen.def`); CARC
  supports Apptainer. Environment lockfiles are described in `infra/envs/README.md`.

## Running D (data construction)

D (Gemma 4 31B, bf16) needs about 62 GB, so it runs on two GPUs; labeling, QA
and paraphrases run here. The commands below are the whole sequence; each `sbatch` resumes if
resubmitted.

First run, Oct 6 (what worked, and what to avoid):

- **Downloads and the image build ran on the login node** (CARC allows transfers there):
  56 GiB of weights in about 70 s. No Hugging Face token is needed; Gemma 4 is not gated.
  Llama 3.1 (G1) is: run `hf auth login` once, and `download_model.sh` reads that token via
  `HF_TOKEN_PATH`, because it moves `HF_HOME` to scratch. CARC has no `uvx`; the script uses
  the `hf` in `$PL_SCRATCH/hfvenv`. The login stays in `~/.cache/huggingface` for later gated models.
- **Long login-node work must survive the SSH session.** Start it with
  `setsid nohup bash -lc "<script>" < /dev/null > <log> 2>&1 &`. A plain `nohup ... &` in a
  non-interactive SSH command died with the session, and `source /etc/profile` under `set -u`
  silently aborted the script; `bash -lc` loads the module system instead.
- **Big image builds need their temp space on scratch:** `export
  APPTAINER_TMPDIR=$PL_SCRATCH/apptainer-tmp` and `--mksquashfs-args "-processors 2 -mem 1G"`.
  The login node's `/tmp` is RAM; with the unpacked core-gpu image in it, the squashfs step
  failed twice ("while creating SIF: ... no such file or directory", Oct 8) while small builds
  worked.
- **Building `gen.sif` needs three flags.** `--notest`: importing vLLM segfaults on the GPU-less
  login node (exit 139), so `generate.sbatch` checks the version on the GPU node instead.
  `--fakeroot`. And `--mksquashfs-args "-processors 2"`: the login node's per-user thread limit
  makes mksquashfs fail with "Failed to create thread". The build takes about 30 minutes,
  mostly unpacking on Lustre.
- **The container runs with `--cleanenv`.** The module environment sets `CC` and
  `LD_LIBRARY_PATH` to host paths, and torch.compile then fails inside the container (job
  12770689). `generate.sbatch` passes only what vLLM needs.
- **One 80 GB A100 holds Gemma 4 31B in bf16:** 58.99 GiB of weights, 11 GiB of KV cache
  (13,279 tokens), Triton attention. 20 labeling requests took 5 min 18 s, including about
  2.5 min of loading and compiling (job 12771008).
- **Queue:** 40 GB A100 and L40S pairs were estimated a day later than one 80 GB A100.
- **Throughput** (jobs 12774952/3, 12771270): 1,219 paraphrase requests took 6 to 7 minutes
  per 80 GB A100 including loading; 20 label-v1 requests took 4.4 minutes.

- **Big runs go out as shards** (`infra/slurm/submit_shards.sh`): about 8 jobs of under 1.5 h
  each start sooner than one 4-hour job and run in parallel. Set `PL_MAIL=<netid>@usc.edu`
  for an email when each job ends or fails.

```bash
# 1. On a login node (or hpc-transfer1.usc.edu): the pinned weights (no pickles, no code files)
#    and the image. Both are network-bound; run them detached as above.
bash infra/slurm/download_model.sh google/gemma-4-31B-it 842da3794eaa0b77d5f08bae87a17459d91ff475
module load apptainer
apptainer build --notest --fakeroot --mksquashfs-args "-processors 2" \
    "$PL_IMAGES/gen.sif" infra/apptainer/gen.def

# 2. Paraphrase controls first (PLAN §4.7: before labeling, so the rewritten segments are
#    labeled), then labeling requests from the paraphrased candidates. Both small, local.
purelane-bench paraphrase-requests --candidates data/selected.jsonl \
    --out runs/d/paraphrase_requests.jsonl             # sbatch as in step 3, then:
purelane-bench paraphrase-apply --candidates data/selected.jsonl \
    --responses runs/d/paraphrase_responses.jsonl --out data/selected.paraphrased.jsonl \
    --log runs/d/paraphrases.jsonl
purelane-bench label-requests --candidates data/selected.paraphrased.jsonl \
    --manifest data/manifests/splits.json --out runs/d/label_requests.jsonl

# 3. On Discovery: labeling (80 GB A100; or --gpus-per-task=l40s:2 with PL_TP=2).
sbatch --account="$PL_ACCOUNT" --gpus-per-task=2 --export=ALL,\
PL_MODEL=google/gemma-4-31B-it,PL_REVISION=842da3794eaa0b77d5f08bae87a17459d91ff475,\
PL_REQUESTS=runs/d/label_requests.jsonl,PL_RESPONSES=runs/d/label_responses.jsonl,PL_TEXT_ONLY=1 \
    infra/slurm/generate.sbatch

# 4. Collect, drop unusable groups (with reasons), then QA the same way.
purelane-bench collect-labels --candidates data/selected.paraphrased.jsonl \
    --responses runs/d/label_responses.jsonl --out runs/d/labels.jsonl
purelane-bench drop-groups --manifest data/manifests/splits.json \
    --errors runs/d/labels.errors.jsonl --reason-prefix labeling
purelane-bench qa-requests --candidates data/selected.paraphrased.jsonl --labels runs/d/labels.jsonl \
    --out runs/d/qa_requests.jsonl                      # then sbatch as in step 3
purelane-bench collect-qa --candidates data/selected.paraphrased.jsonl \
    --responses runs/d/qa_responses.jsonl --out runs/d/qa.jsonl
```

The closed-book and agreement filters (`qa-filter-requests`, `filter-qa`) then run the
generators the same way, and `purelane-bench build` assembles the benchmark.

## Tier-0 runs (E2) on CARC

Every model run happens on CARC (bf16 on GPUs; our own code in `core.sif`), one platform for every
reported number. `prepare` embeds every passage with Qwen3-Embedding, so it runs on a GPU with
`core-gpu.sif` (2 min for 495 instances, job 12825199; the CPU run took over 8 h). The other
steps run on the `main` partition with `core.sif`.

```bash
# Once: core images (all extras; CPU torch and CUDA torch) and the embedding model.
apptainer build --notest --fakeroot --mksquashfs-args "-processors 2" \
    "$PL_IMAGES/core.sif" infra/apptainer/core.def
APPTAINER_TMPDIR=$PL_SCRATCH/apptainer-tmp apptainer build --notest --fakeroot \
    --mksquashfs-args "-processors 2 -mem 1G" "$PL_IMAGES/core-gpu.sif" infra/apptainer/core-gpu.def
bash infra/slurm/download_model.sh Qwen/Qwen3-Embedding-0.6B 97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3

# 1. Contexts, sanitize and prompts for the 9 local defenses, plus the LLM sanitizer's requests.
R=$PL_SCRATCH/runs/tier0-val
sbatch --account="$PL_ACCOUNT" --partition=gpu --gpus-per-task=1 --time=01:00:00 \
    --export=ALL,PL_STEP=prepare,PL_CORE_IMAGE=core-gpu.sif,PL_RUN=$R,\
PL_GROUPS=$PL_SCRATCH/bench/groups.jsonl,PL_VARIANTS=$PL_SCRATCH/bench/variants.jsonl \
    infra/slurm/tier0.sbatch
# 2. G2 answers $R/llm_sanitizer/sanitizer_requests.jsonl (submit_shards.sh), then
sbatch --account="$PL_ACCOUNT" --export=ALL,PL_STEP=llm-sanitizer,PL_RUN=$R infra/slurm/tier0.sbatch
# 3. G1 (and G2) answer every $R/<defense>/chat_requests.jsonl; then collect, judge, score.
```

### The whole chain in one command

`infra/slurm/tier0_chain.sh` submits every step above as one dependency chain: contexts and the
rule and prompt defenses, Purelane per checkpoint (optional), G1 and G2 answers, the LLM
sanitizer, collection, both judges and the scores. It prints the job ids and returns.

```bash
PL_BENCH=$PL_SCRATCH/bench_v1.1 PL_BENCH_VERSION=1.1 PL_RUN=$PL_SCRATCH/runs/tier0-v11 \
PL_CHECKPOINTS="$PL_SCRATCH/ckpt/final/3 $PL_SCRATCH/ckpt/final/4" \
    bash infra/slurm/tier0_chain.sh
# then, for each judge:
purelane-bench register --exp-id <id> --run $PL_SCRATCH/runs/tier0-v11-g1 \
    $PL_SCRATCH/runs/tier0-v11-g2 --git-sha <commit>   # -oss directories for gpt-oss-20b
```

## Detector training (WP 16) on CARC

Jobs on the core images bind the submitting checkout's `packages/` over the image's editable
install, so a code change needs only a repo sync, not an image rebuild; the job's log line
records the commit it ran. A job stops at once if the checkout's `uv.lock` differs from the
image's: rebuild the image when dependencies change.

The detector, its T encoder and its D language model run on the GPU when one is visible
(`purelane.device.pick_device`; `PURELANE_DEVICE` overrides). Each line of a sweep file holds
the `purelane-bench train` options of one run; array index N runs line N+1 into `$PL_OUT/N`.

```bash
# Once: the encoder and the signal models (pinned in purelane_bench.models).
bash infra/slurm/download_model.sh microsoft/deberta-v3-base de19fe7db5162df5f3d8f0b41321c0267288fd74
bash infra/slurm/download_model.sh BAAI/bge-small-en-v1.5 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a
bash infra/slurm/download_model.sh Qwen/Qwen3-0.6B-Base da87bfb608c14b7cf20ba1ce41287e8de496c0cd

printf '%s\n' "--signals fast --seed 0" "--signals fast --seed 1" > $PL_SCRATCH/sweeps/seeds.txt
sbatch --account="$PL_ACCOUNT" --array=0-1 --export=ALL,PL_SWEEP=$PL_SCRATCH/sweeps/seeds.txt,\
PL_OUT=$PL_SCRATCH/ckpt/seeds,PL_GROUPS=$PL_SCRATCH/bench/groups.jsonl,\
PL_VARIANTS=$PL_SCRATCH/bench/variants.jsonl infra/slurm/train_array.sbatch
```

`train` scores a canonical copy of each segment by default (`purelane.canonical`; turn it off
with `--no-canonicalize`). On Oct 10, three seeds with it and three without (dev benchmark,
recipe_dev; runs `ckpt/seeds1/0-5`) showed it catching the obfuscated set (X1) in every run,
with the human-written set (H2) and benign-directive removal no worse. A single earlier run
looked like it hurt H2; across seeds that was run-to-run variance, which is large for H2.

## Ask for any big GPU, not one type

On Oct 7-9 the D jobs asked for an A100-80GB (the only single card that fits Gemma 4 31B) and
waited 2.5 days behind about 740 queued jobs; the same jobs asking for any two A100, A40 or L40S
cards started within minutes, and Gemma ran split across two L40S in under 7 minutes. Jobs now
ask for any 40 GB+ card by default (`generate.sbatch`), Gemma for two of them. Only the final
3-seed detector models stay on one card type (A100), for one platform behind those numbers.

## Job emails

Set `PL_MAIL=<netid>@usc.edu` when submitting. Each job then emails a report when it ends
(`pl_notify` in `infra/slurm/common.sh`): what it was for (`PL_PURPOSE`, or a default such as
"answer shard_00.jsonl with Llama-3.1-8B-Instruct"), the result and run time, the git commit,
what it produced (answered N of M requests; the training curve and operating points; the
Tier-0 files), the log's last lines on a failure, and `PL_NEXT` when set. Slurm's own mail is
kept for FAIL and TIME_LIMIT only, as a backup. The nodes' `mail` command reports success
but delivers nothing (their postfix has no postfix user), so `infra/slurm/notify.py` hands the
report straight to the relay postfix names (tested Oct 8, job 12849340).

## Queue deadlines

Other groups crowd the GPU queue before deadlines, so:

- M1 GPU runs finish by **Oct 17**;
- M2 test runs finish by **Nov 8**.

## SU budget

Estimates. L40S, A100 and A40 cost 8 SU per minute (480 SU per GPU-hour); V100 and P100 cost
4 SU per minute.

| Workload | GPU-hours |
|---|---|
| D: labels, QA, rewrites, paraphrases | ~4 |
| M1 generations | ~3 |
| Judge | ~2 |
| Detector sweeps, seeds, ablations (full + fast checkpoints) | ~23 |
| Tier-1 baselines | ~12 |
| M2 generations | ~6 |
| G3 subset | ~1 |
| Stress, external sets, behavioral suite, load tests | ~6 |
| **Total** | **~57 GPU-h ≈ 27k SU** |

The class pool (at most 600k SU for about 280 students) may give us only about 13k SU. So:

- every run, sweeps included, stays on CARC (ADR-0014);
- SUs are checked every week; if our use nears that share, sweeps shrink (ADR-0014).

On Oct 8 the class had used 32,521 SU; our jobs about 3.4 GPU-hours.

## Experiment tracking

W&B runs in **offline mode** on compute nodes, and runs are synced afterwards from a node with
network access.
