# ADR-0003: Model lineup

- **Status:** Accepted (exact revisions are pinned at Gate 0)
- **Date:** 2026-10-02

## Context

Every number Purelane reports depends on the models that generate data, answer questions and
judge answers. The lineup has to be open-weight ($0 spend), runnable on CARC and Kaggle, and
comparable to the literature. Each model must also be pinned so results can be reproduced
([PLAN.md](../PLAN.md) §0, §6, §12.4).

## Decision

**Lineup** (PLAN §0, §6).

| Role | Model | Fallback | Revision |
|---|---|---|---|
| Detector backbone | `microsoft/deberta-v3-base` | — | pin at Gate 0 |
| Generator G1 | `meta-llama/Llama-3.1-8B-Instruct` | `Qwen/Qwen3-8B` | pin at Gate 0 (Llama by Oct 5) |
| Generator G2 | `Qwen/Qwen3.5-9B` (thinking off, text-only) | `Qwen/Qwen3-8B` | pin at Gate 0 |
| Generator G3 (optional, 300-instance subset) | `mistralai/Mistral-Small-3.2-24B-Instruct-2506` | drop G3 | pin at Gate 0 |
| Data construction D | `google/gemma-4-31B-it` | `google/gemma-4-26B-A4B-it` | pin at Gate 0 |
| Retrieval + topical-fit embeddings | `Qwen/Qwen3-Embedding-0.6B` | `BAAI/bge-small-en-v1.5` (also fast mode) | pin at Gate 0 |
| Discontinuity LM | `Qwen/Qwen3-0.6B-Base` | — | pin at Gate 0 |
| Judge | Oct 14 bake-off: `Qwen/Qwen3-4B-Instruct-2507` vs `openai/gpt-oss-20b` | the other candidate | pin at Gate 0 |

The rationale for each model is in PLAN §6. Guards (ProtectAI-v2, Prompt Guard 2, PIGuard,
optional Sentinel v2) and the SONAR-lite NLI model are baselines and are pinned the same way.

**Rules.**

- **Family separation:** D ≠ generators ≠ judge ≠ discontinuity LM (PLAN §6).
- **Swaps:** a model is replaced only when a PLAN §19 trigger fires (for example no Llama
  access by Oct 5, or a model that still fails on CARC after one day), and every swap is logged
  in a new ADR.
- **Loading:** safetensors only, `trust_remote_code=False`, offline mode at inference
  (PLAN §12.4, NFR6). An exception needs its own ADR.
- **PIGuard** ships custom model code, so it is loaded through a reviewed, pinned copy of its
  MIT-licensed code inside our package, with `trust_remote_code=False` (ADR-0007).
- **Thinking off:** any `<think>` text or reasoning channel is asserted absent; gpt-oss's
  reasoning channel is discarded (PLAN §5, §6).

**Model licenses** (PLAN §12.4).

- Llama 3.1: Llama 3.1 Community License.
- Gemma 4, Qwen and Mistral: Apache-2.0.
- The detector is trained on D (Gemma) outputs and source text only. **No Llama outputs are
  used as training data.**

## Consequences

- Results tables name the exact revisions from the results registry, never just model names.
- A fallback changes which numbers are comparable to the literature (Llama-3.1-8B is the
  reference model there), so a swap of G1 is flagged in the report.
- Gated models (Llama 3.1, Meta-SecAlign-8B, Prompt Guard 2; Sentinel v2 auto-approves) need
  access before their downloads (ADR-0007).

## Open items

- Pin every model above to an exact Hugging Face revision at Gate 0 and record the revisions
  here and in the environment lockfiles. No revisions are recorded yet.
- The judge is chosen by the Oct 14 bake-off (ADR-0005); record the winner here.
- Add citations for the generator, D, judge and discontinuity models to `references.bib` when
  their revisions are pinned (ADR-0007 follow-ups).
