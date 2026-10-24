# ADR-0014: CARC is the only compute platform

- **Status:** Accepted
- **Date:** 2026-10-08
- **Supersedes:** ADR-0009 (Kaggle-first fallback), and the Kaggle rows of PLAN §14 and §19

## Context

ADR-0009 made Kaggle the fallback while we had no CARC account, and PLAN §14 sends detector
sweeps to Kaggle and Colab to save SUs. The compute allocation has been active since Oct 6, and
D, the QA filters and the Tier-0 preparation now run on CARC.

Splitting runs across platforms puts different GPUs, drivers, precisions and package builds
behind numbers that end up in the same table. The Kaggle runs so far also showed platform
problems of their own: Gemma 4 31B does not fit on two T4s, Triton attention needs more shared
memory than a T4 has, an L4 shape silently ran on the CPU, and a kernel push drops its secrets.

On Oct 8 the shared pool had used 32,521 of 600,000 SU, and our jobs about 3.4 GPU-hours
(about 1,600 SU). PLAN §14 estimates our whole project at about 57 GPU-hours (27k SU).

## Decision

1. **Every model run happens on CARC:** D, G1 and G2, the judge, the baselines, detector
   training and sweeps, Tier-0 preparation (Qwen3-Embedding on a GPU in `core-gpu.sif`) and the
   GPU smoke suite. Kaggle and Colab are not used, also not when the queue is slow.
2. **The Kaggle outputs stay reference-only.** `runs/d/kaggle_reference/` and the provisional
   `data/bench` built from Kaggle filter runs feed no reported number; the benchmark is rebuilt
   from CARC runs.
3. **SUs are still checked every week** (`myaccount`, and our own GPU-hours from `sacct`). If
   our use nears the share PLAN §14 assumes, sweeps shrink (fewer grid points, the fast mode
   first) instead of moving to another platform; the owner decides that in a new ADR.
4. **Queue deadlines stand** (docs/carc.md): M1 GPU runs finish by Oct 17, M2 test runs by
   Nov 8. Short jobs and shards are used so backfill can start them sooner.

## Consequences

- One platform and precision (bf16 on A100 or comparable) behind every reported number.
- Waiting for the queue replaces running on Kaggle: D jobs that need an A100-80GB can wait
  hours. That time is planned around, not avoided.
- `infra/kaggle/` stays in the repo for the record but is not part of any reported run.
- PLAN §14 and §19 still describe the Kaggle plan; this ADR is the current rule.
