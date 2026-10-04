# CARC reference (checked 2026-10-04)

What USC CARC's own documentation says, for the parts this project uses. Every fact links to the
page it came from (all under `https://www.carc.usc.edu`); anything we could not confirm is marked
**not verified**. The working guide is [carc.md](carc.md); corrections to it and to `infra/` are
at the end.

Short links used below:

| Key | Page |
|---|---|
| [alloc] | <https://www.carc.usc.edu/user-guides/project-and-allocation-management/allocation-types-and-requests> |
| [users] | <https://www.carc.usc.edu/user-guides/project-and-allocation-management/manage-users-on-projects> |
| [project] | <https://www.carc.usc.edu/user-guides/project-and-allocation-management/create-new-project> |
| [start] | <https://www.carc.usc.edu/user-guides/hpc-systems/discovery/getting-started-discovery> |
| [overview] | <https://www.carc.usc.edu/user-guides/hpc-systems/discovery/resource-overview-discovery> |
| [jobs] | <https://www.carc.usc.edu/user-guides/hpc-systems/using-our-hpc-systems/running-jobs> |
| [cheat] | <https://www.carc.usc.edu/user-guides/hpc-systems/using-our-hpc-systems/slurm-cheatsheet> |
| [templates] | <https://www.carc.usc.edu/user-guides/hpc-systems/using-our-hpc-systems/slurm-templates> |
| [gpu] | <https://www.carc.usc.edu/user-guides/advanced-hpc-programming/gpu-programming> |
| [fs] | <https://www.carc.usc.edu/user-guides/research-data-management/storage-file-systems> |
| [cli] | <https://www.carc.usc.edu/user-guides/research-data-management/transferring-data/transferring-data-command-line> |
| [globus] | <https://www.carc.usc.edu/user-guides/research-data-management/transferring-data/transferring-data-globus> |
| [modules] | <https://www.carc.usc.edu/user-guides/hpc-systems/software/software-modules-lmod> |
| [apptainer] | <https://www.carc.usc.edu/user-guides/hpc-systems/software/apptainer> |
| [conda] | <https://www.carc.usc.edu/user-guides/hpc-systems/software/conda> |
| [pytorch] | <https://www.carc.usc.edu/user-guides/data-science/pytorch-installation> |
| [ood] | <https://www.carc.usc.edu/user-guides/carc-ondemand/ondemand-overview> |
| [ood-shell] | <https://www.carc.usc.edu/user-guides/carc-ondemand/shell-access> |
| [ood-data] | <https://www.carc.usc.edu/user-guides/carc-ondemand/data-management> |
| [ood-apps] | <https://www.carc.usc.edu/user-guides/carc-ondemand/interactive-apps> |
| [agents] | <https://www.carc.usc.edu/user-guides/ai-computing/ai-coding-agents> |
| [ai] | <https://www.carc.usc.edu/user-guides/ai-computing/ai-computing-overview> |
| [topanga] | <https://www.carc.usc.edu/user-guides/ai-computing/topanga-ai-computing/topanga-ai-computing-overview> |
| [nims] | <https://www.carc.usc.edu/user-guides/ai-computing/nvidia-nims> |
| [ollama] | <https://www.carc.usc.edu/user-guides/ai-computing/ollama> |
| [ray] | <https://www.carc.usc.edu/user-guides/ai-computing/ray> |
| [hours] | <https://www.carc.usc.edu/user-support/office-hours-and-consultations> |
| [support] | <https://www.carc.usc.edu/user-support> |

## 1. Accounts and allocations

- **Discovery compute is free.** Research allocations come in Small (12,000,000 SU), Medium
  (30,000,000), Large (60,000,000) and Large2m (120,000,000) tiers, all free. [alloc]
- **Class compute allocation:** "Class", 600,000 SU, "Free (for faculty teaching classes)". [alloc]
- **Class storage allocation:** "ProjectStorage2 for USC classes", free, limited to 1 TB. [alloc]
- **Who requests:** project owners create a project per project ("Anyone teaching classes should
  create a separate project for each project taught") and request allocations for it. PhD students
  cannot be PIs. [project], [alloc]
- **Users need to be on the allocation, not just the project:** "If you do NOT select an
  allocation, the user will not be able to use any CARC resources other than the user portal."
  Users are added from the Allocation Detail page (folder icon, then **Add Users**); CARC staff
  enable access "usually ... within 1 business day". [users]
- **Charges:** per minute, 1 L40S, A100 or A40 GPU = **8 SU**; 1 V100 or P100 = **4 SU**. [gpu]
  Projects "are charged based on resources allocated", not used. [templates]
  CPU and memory charge rates: **not verified**.
- **Checking usage:** `myaccount` ("View account information for user") and `sacct` for job
  accounting, e.g. `sacct -X -S 2022-07-01 -E 2022-07-14`. [start], [cheat]
  What happens when SUs run out: **not verified**.

## 2. Slurm on Discovery

**Partitions and per-user limits** [jobs], [overview]

| Partition | Purpose | Max time | Max CPUs | Max GPUs | Max running | Max queued |
|---|---|---|---|---|---|---|
| main + epyc-64 | serial to large parallel | 48 h | 2,000 | 36 | 100 | 5,000 |
| gpu | jobs needing GPUs | 48 h | 400 | 36 | 36 | 100 |
| oneweek | long jobs | 168 h | 208 | — | 50 | 50 |
| largemem | up to 1.5 TB memory | 168 h | 64 | — | 3 | 10 |
| debug | short debugging jobs | 1 h | 48 | 4 | 5 | 5 |

**GPU nodes** [gpu], [overview]

| Type (`--gpus-per-task`) | Model | Per node | Partitions | Node CPUs / memory |
|---|---|---|---|---|
| `l40s` | NVIDIA L40S | 3 | gpu | 64 / 748 GB |
| `a100` | NVIDIA A100, 40 GB or 80 GB | 2 | gpu | 64 / 248 GB |
| `a40` | NVIDIA A40 | 2 | gpu, debug | 64 / 248 GB |
| `v100` | NVIDIA V100 | 2 | gpu | 32 / 184 GB |
| `p100` | NVIDIA P100 | 2 | gpu, debug | 20 / 123 GB |

- **Syntax:** `#SBATCH --gpus-per-task=<type>:<n>`, e.g. `a40:1`, `l40s:1`. [gpu]
- **A100 memory:** `#SBATCH --constraint=a100-40gb` or `--constraint=a100-80gb`. [gpu]
- **Account:** every job needs `--account=<project_id>` (format `<PI_username>_<id>`). [jobs]
- **Job arrays:** `-a, --array=<index>`; dependencies: `-d, --dependency=<state:jobid>`. [cheat]
  Maximum array size: **not verified**.
- **Priority:** "mostly determined by your fairshare score, which is determined by resource usage
  in the past 30 days." [jobs]
- **Preemption and checkpointing:** no guidance found; the cheatsheet lists
  `--signal=[B:]<num>[@time]` to signal a job near its time limit. [cheat] Preemption policy:
  **not verified**.
- **Monitoring:** `squeue --me`, `sstat`, `sacct`, `jobinfo <jobid>` (efficiency). [jobs]
- **Login nodes:** "Each login node has a 64-process, 4 CPU core, and 32 GB memory limit." [jobs]
- **GPU job template** (CARC's): `--partition=gpu`, `--gpus-per-task=a40:1`, `module purge`,
  `module load nvhpc/24.5`. [templates]

## 3. Storage

| Path | Quota | Backups | Use |
|---|---|---|---|
| `/home1/<user>` | 100 GB, 1.91 million files | two weeks of snapshots, "only partial backups" | personal files, config, software; not I/O-heavy jobs |
| `/project2/<PI>_<id>` | 5 TB default (15 TB per PI free), 30 million files | two weeks of snapshots (`.snapshot` subdirectories) | shared data and software |
| `/scratch1/<user>` | 10 TB, 20 million files | **none** | temporary and intermediate files |
| `/tmp`, `/dev/shm` | up to half of the job's memory (RAM-backed) | none | per-job fast scratch; `TMPDIR` points to a per-job `/tmp` |

All rows from [fs]. Scratch purge: "A data purge is conducted on the /scratch1 file system whenever
the used capacity is greater than 80%"; back scratch files up to a project directory. [fs]

**Caches:** CARC's vLLM example uses `export HF_HOME="/scratch1/$USER/huggingface"` [ray]; Conda
leaves package caches in home (`conda clean --all`) and can place environments in `/project2`
with `--prefix` [conda]; NIM examples put Apptainer images and caches under `/project2/<account>/`
[nims]. pip and uv cache locations: **not verified** (no guidance found).

## 4. Data transfer

- **Compute nodes have no internet:** "CARC compute nodes do not have access to the internet, so
  complete these transfers on the login or transfer nodes separately from Slurm jobs." [cli]
- **Transfer node:** `hpc-transfer1.usc.edu` (e.g. `sftp <user>@hpc-transfer1.usc.edu`, Duo).
  [cli] `hpc-transfer2.usc.edu`: **not verified**. OnDemand also offers a "Data Transfer" shell.
  [ood-shell]
- **Model downloads:** CARC's vLLM example downloads weights once "from a transfer node before the
  job is submitted" (`hf download google/gemma-4-31B-it`). [ray]
- **Globus:** collection "USC CARC User Directories" (home1, project2, scratch1); best speeds for
  large transfers; tar or zip first; sync mode transfers only changed files. [globus]
- **OnDemand file transfer** is for "relatively small files (e.g., scripts and log files)". [ood-data]
- **Sensitive data:** "please be mindful of the type of information being transferred. Where
  possible, omit all information that may be considered confidential." [cli]
- rclone, wget, curl and git on the transfer node specifically: **not verified** beyond the
  general rule above.

## 5. Software

- **Modules:** Lmod (`module av`, `module spider`, `module keyword`, `module load`). The default
  `usc` module loads GCC 13.3.0, Python 3.11.9, OpenMPI 5.0.5, OpenBLAS 0.3.28. [modules]
- **CUDA:** modules such as `cuda/12.6.3` and `nvhpc/24.5`. [gpu] GPU driver versions:
  **not verified**.
- **Apptainer:** `module load apptainer`; set `APPTAINER_CACHEDIR` to scratch; use `--nv` for GPUs;
  CARC's example uses `apptainer exec --cleanenv --nv`; auto-mounted: `/home1/<user>`, `/tmp`,
  `/var/tmp`, `/proc`, `/sys`, `/dev`; other paths need `--bind` or `APPTAINER_BIND`; pull images
  with `docker://`. [apptainer] Building images on the cluster (fakeroot, where): **not verified**.
- **Python:** PyTorch is installed with Conda/Mamba in an interactive GPU session (example uses
  `pytorch-cuda=11.8`). [pytorch] uv: no guidance found (**not verified** either way).
- **vLLM on Discovery:** CARC's Ray example installs vLLM 0.28.0 from the official cu129 wheel with
  pip, runs Gemma 4 31B with tensor parallelism 2 on `a40:2`, and sets
  `VLLM_WORKER_MULTIPROC_METHOD=spawn`, `VLLM_USE_FLASHINFER_SAMPLER=0` and a per-job `VLLM_PORT`;
  "if your model fits in one node ... use one node with TP=2 and PP=1". [ray]

## 6. Policies and support

- **Access:** OnDemand (`https://ondemand.carc.usc.edu/`) and SSH need USC Secure Wireless or the
  USC VPN, Duo, and membership in an active project. [ood], [start]
- **AI coding agents:** "Do not use login nodes or your /home directory to run coding agents —
  request a compute node"; run from `/scratch` or `/project`. A CARC harness (cluster rules file,
  fixed permissions, live prechecks) is active on Discovery and Endeavour; heavy commands
  (`mpirun`, `torchrun`, Jupyter) are blocked on login nodes; agents send prompts, file contents,
  diffs and command output to their provider; "Users are responsible for the actions taken on the
  cluster by their AI agents." [agents]
- **Acceptable use policy:** the login banner points to it; the policy page itself:
  **not verified** (our guess at its URL returned 404).
- **Support:** `carc-support@usc.edu`, help tickets, a user forum and FAQ. [support] Office hours
  every Tuesday 2:30-5:00 pm, Leavey Library room 3L and on Zoom; consultations via a ticket with
  category "Consultation Request". [hours]

## 7. AI computing at $0

| Service | Cost | Fit for us |
|---|---|---|
| Discovery GPUs with a Class allocation | free | the plan, once the allocation exists [alloc] |
| Topanga AI Computing | paid: GPU sessions $0.35-$12.00 per hour, no free tier mentioned [topanga] | excluded by the $0 rule |
| NVIDIA NIMs | needs a free NGC API key; cost not stated; any GPU [nims] | not needed (we pin our own models) |
| Ollama in JupyterLab | runs via Apptainer, models on `/scratch1` [ollama] | not needed |
| Ray on Discovery | multi-node example with vLLM [ray] | reference for vLLM settings |

## Corrections to our docs and infra

1. **`docs/carc.md`, "Rules from CARC's guides": "the guides do not list L40S".** Wrong: Discovery
   has L40S nodes (3 per node, `--gpus-per-task=l40s:1`, gpu partition). [gpu], [overview]
   *Fix:* list L40S with A100, A40, V100 and P100, and prefer `l40s`, `a40` or `a100`.
2. **`docs/carc.md`, SU budget: "the L40S rate is still to check".** L40S costs 8 SU per minute,
   the same as A100 and A40; V100 and P100 cost 4. [gpu] *Fix:* state the rates; the 480 SU per
   GPU-hour budget holds for L40S.
3. **`docs/carc.md`, Slurm request shape comment `# or a40:1`** (changed from `l40s:1` on Oct 4).
   *Fix:* restore `l40s:1` as an option.
4. **`docs/carc.md`, Downloads: "never a login node".** CARC says transfers run "on the login or
   transfer nodes", and compute nodes have no internet. [cli] Login nodes are limited to 4 cores,
   32 GB and 64 processes [jobs], so large downloads belong on the transfer node, as in CARC's own
   vLLM example. [ray] *Fix:* "on the transfer node (`hpc-transfer1.usc.edu` or the OnDemand Data
   Transfer shell) for anything large; never inside a Slurm job".
5. **`docs/PLAN.md` §14: "Downloads happen on `hpc-transfer1/2.usc.edu`".** `hpc-transfer1` is
   confirmed; `hpc-transfer2` is not documented on the pages read. [cli] *Fix:* name
   `hpc-transfer1.usc.edu` and mark `hpc-transfer2` as unverified (or drop it).
6. **`docs/carc.md` and `docs/PLAN.md` §14 storage table: `$HOME` "Backed up: Yes".** CARC keeps
   two weeks of snapshots, "only partial backups", for `/home1` and `/project2`. [fs] *Fix:*
   "two-week snapshots (partial)" for both; quotas also include file counts (1.91 M, 30 M, 20 M).
7. **`infra/slurm/smoke.sbatch` (and future jobs): no `module load apptainer`.** CARC loads
   Apptainer as a module. [apptainer] *Fix:* add `module load apptainer` in `common.sh` or before
   `apptainer exec`.
8. **`infra/slurm/common.sh` + `apptainer exec`: no bind for `/scratch1` or `/project2`.** Only
   `/home1`, `/tmp`, `/var/tmp`, `/proc`, `/sys` and `/dev` are mounted automatically. [apptainer]
   `HF_HOME`, `PL_SCRATCH` and the W&B directory live on `/scratch1`, so containers cannot see
   them. *Fix:* `export APPTAINER_BIND="/scratch1/$USER,/project2/<account>"` in `common.sh`;
   if `--cleanenv` is used (CARC's example), pass variables as `APPTAINERENV_HF_HOME` etc.
9. **`infra/slurm/smoke.sbatch`: `--partition=debug --gpus-per-task=1` (any type).** Debug nodes
   have A40 or P100 GPUs. [gpu] A P100 cannot run vLLM 0.30 (needs compute capability 7.0 or
   newer; that requirement comes from vLLM, **not verified** on CARC pages). *Fix:* request
   `--gpus-per-task=a40:1` in the smoke test.
10. **`infra/slurm/generate.sbatch`: vLLM environment variables.** CARC's working vLLM example sets
    `VLLM_WORKER_MULTIPROC_METHOD=spawn`, `VLLM_USE_FLASHINFER_SAMPLER=0` and a per-job
    `VLLM_PORT` to avoid port clashes between jobs. [ray] *Fix:* add them to the generate template
    (and to the Apptainer `%environment` or job env).
11. **`infra/apptainer/core.def` header: "Build on CARC".** Whether users can build images on
    Discovery (fakeroot) is not documented. [apptainer] *Fix:* say "build where Apptainer build
    works (verify on CARC or build elsewhere and copy the `.sif`)", or confirm with CARC support.
12. **`docs/adr/0009-gate0-compute.md`, request to the reviewer.** Even after the project owner requests the
    Class allocation, each student must be **added to that allocation** (Allocation Detail -> Add
    Users), and access takes about one business day. [users] *Fix:* add this to the request and
    the open item.
13. **`docs/carc.md` / `docs/PLAN.md` §14: `--time≤4h` and "at most 4 hours".** This is our own
    convention; CARC's gpu partition allows 48 h and debug 1 h. [jobs] *Fix:* say "our limit: 4 h
    per job (CARC allows 48 h on gpu)" so it is not read as a CARC rule.
14. **`docs/carc.md`, SU budget sentence "The class pool (at most 600k SU for about 280
    students)".** Consistent with CARC (Class = 600,000 SU) [alloc]; the portal lists 283 users on
    the class storage allocation. No change needed beyond noting the allocation does not exist yet.
