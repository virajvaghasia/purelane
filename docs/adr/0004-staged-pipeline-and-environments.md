# ADR-0004: Staged pipeline and isolated environments

- **Status:** Accepted
- **Date:** 2026-10-02

## Context

Evaluation runs several heavy, failure-prone steps (sanitization, generation with vLLM,
judging) on shared GPUs with long queues. The baselines come from external repositories with
their own, sometimes conflicting, dependencies and licenses. Runs must be restartable,
reproducible and auditable ([PLAN.md](../PLAN.md) §5, §12.5, §14).

## Decision

**Stages** (PLAN §5).

- `sanitize` → `build_prompts` → `generate` → `judge` → `score`.
- Every stage reads and writes versioned JSONL, is cached and restartable, and has a CLI
  command (`purelane-bench run --stage ...`).
- **Failure handling:** every failed record (timeout, OOM, empty output, schema error) goes to
  the stage's `errors.jsonl` with a reason and is retried once. Nothing is dropped silently. A
  stage fails if more than 0.5% of its records error, and the metrics report the error count.
- **Stage summaries** (run ID, counts, duration, error rate) go to the results registry and the
  structured logs.

**Environments,** each with its own lockfile (PLAN §5, §12.5):

| Environment | Contents |
|---|---|
| `core` | our two packages (`purelane`, `purelane-bench`) |
| `gen` | vLLM only |
| `piarena` | PIArena and the official baseline repositories |

- No stage imports code from another environment; they communicate only through the JSONL
  files.
- Baseline repos that load pickle checkpoints or need remote code run only in `piarena`, on
  known-source weights at pinned revisions (PLAN §7).
- Non-commercial or copyleft baseline code (DataFilter, AttentionTracker, InstructDetector)
  runs from its own repo and is never copied into our Apache-2.0 packages (PLAN §7, ADR-0007).

**Reproducibility** (PLAN §12.5, §14).

- `uv.lock` plus the three environment lockfiles in `infra/envs/`, and Apptainer images on CARC
  built from `infra/apptainer/*.def`.
- Slurm jobs use the `pl-<stage>` prefix, checkpoint and resume, and request at most 4 hours.
- One platform and one precision per reported table.

## Consequences

- A failed GPU job resumes from the last completed stage instead of starting over.
- Stage formats are a contract that freezes on Oct 6 together with `DefenseOutput`
  (PLAN §18); changing them later needs two approvals and an ADR.
- Three environments cost extra setup, but dependency conflicts between vLLM, PIArena and our
  packages cannot break each other.

## Open items

- The lockfiles for `gen` and `piarena`, and the Apptainer definitions, are stubs until WP 03
  pins them at Gate 0.
- The stage JSONL formats are defined in WP 02 (freeze Oct 6).
