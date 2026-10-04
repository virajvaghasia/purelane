# CARC guide

> **Status (Oct 4):** we can log in and use the class storage, but `myaccount` reports *No
> cluster accounts found*: there is no GPU account yet. CARC's **Class** compute allocation
> (600,000 SU, free) must be requested by the project owner for project `<account>`; until it
> exists, GPU work runs on Kaggle
> ([ADR-0009](adr/0009-gate0-compute.md), `infra/kaggle/README.md`) until the reviewer confirms a
> class compute allocation.

How the project uses USC CARC Discovery (PLAN §14). Kaggle and Colab are the fallback, and the
default for sweeps.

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

| Location | Size | Backed up | Use for |
|---|---|---|---|
| `/scratch1/$USER` | 10 TB | No; purged when the filesystem is over 80% full | Models, caches, checkpoints |
| `$HOME` | 100 GB | Yes | Environments built from lockfiles |
| `/project2/<account>/purelane/` | Keep under 20 GB of the class's 1 TB | — | Final data and results only |

Nothing irreplaceable lives only on `/scratch1`: it is also in git or on Hugging Face.

## Downloads

Download models and data from a **data transfer node**, never a login node: in OnDemand,
choose the Data Transfer shell (Clusters menu). For large transfers CARC recommends Globus;
OnDemand's browser upload and download are for small files only (scripts, logs).

## Rules from CARC's guides (checked Oct 4)

- Login nodes (`discovery1`, ...) are for small commands. CARC terminates coding agents or
  heavy processes there; request a compute node.
- `debug` partition: at most 1 hour, 4 GPUs. `gpu` partition: at most 48 hours.
- Discovery's documented GPU types are A100, A40, V100 and P100; the guides do not list L40S.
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
  #SBATCH --gpus-per-task=a100:1        # or a40:1
  #SBATCH --constraint=a100-80gb        # only when 80 GB is needed
  #SBATCH --account=<acct>
  #SBATCH --time=04:00:00               # at most 4 hours
  ```

- **Job names:** `pl-<stage>`, for example `pl-generate` or `pl-train`.
- Use the `debug` partition for smoke tests and job arrays for sweeps.
- Every job checkpoints and can resume.
- Templates live in `infra/slurm/`:
  - `common.sh`: shared environment setup (scratch paths, caches, offline flags);
  - `smoke.sbatch`: a debug-partition GPU smoke test;
  - `generate.sbatch`: vLLM generation for one stage;
  - `train_array.sbatch`: a job array for training seeds or sweep points.
- Container definitions live in `infra/apptainer/` (`core.def`, `gen.def`); CARC supports
  Apptainer. Environment lockfiles are described in `infra/envs/README.md`.

## Queue deadlines

Other groups crowd the GPU queue before deadlines, so:

- M1 GPU runs finish by **Oct 17**;
- M2 test runs finish by **Nov 8**.

## SU budget

Estimates. A100 and A40 cost 8 SU per minute (480 SU per GPU-hour); the L40S rate is still to
**check**.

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

- CARC runs vLLM batches, PISanitizer and the final runs;
- **sweeps run on Kaggle** (about 30 GPU-hours per week per account) and Colab;
- SUs are checked every week.

If more than 70% of our share is used by Nov 1, all training moves to Kaggle and CARC is used
for final runs only (PLAN §19).

## Experiment tracking

W&B runs in **offline mode** on compute nodes, and runs are synced afterwards from a node with
network access.
