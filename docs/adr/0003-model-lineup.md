# ADR-0003: Model lineup

- **Status:** Accepted; revisions pinned 2026-10-03 (Gate 0)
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
| Detector backbone | `microsoft/deberta-v3-base` | — | `de19fe7` (see below) |
| Generator G1 | `meta-llama/Llama-3.1-8B-Instruct` | `Qwen/Qwen3-8B` (`b968826`) | `0e9e39f` |
| Generator G2 | `Qwen/Qwen3.5-9B` (thinking off, text-only) | `Qwen/Qwen3-8B` (`b968826`) | `c202236` |
| Generator G3 (optional, 300-instance subset) | `mistralai/Mistral-Small-3.2-24B-Instruct-2506` | drop G3 | `95a6d26` |
| Data construction D | `google/gemma-4-31B-it` | `google/gemma-4-26B-A4B-it` (`4d7ae49`) | `842da37` |
| Retrieval + topical-fit embeddings | `Qwen/Qwen3-Embedding-0.6B` | `BAAI/bge-small-en-v1.5` (also fast mode, `5c38ec7`) | `97b0c61` |
| Discontinuity LM | `Qwen/Qwen3-0.6B-Base` | — | `da87bfb` |
| Judge | Oct 14 bake-off: `Qwen/Qwen3-4B-Instruct-2507` vs `openai/gpt-oss-20b` | the other candidate | `cdbee75` / `6cee5e8` |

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

## Gate 0 outcome (2026-10-03)

The open item "pin every model" is resolved. Full 40-character revisions, licenses, gating and
weight patterns are in `purelane_bench/models.py`, which is the single source the code loads
from; `tests/unit/test_models.py` checks it. Revisions were read from the Hugging Face API.

- **Every model loads from safetensors.** `microsoft/deberta-v3-base` is the exception that
  needed a decision: its `main` branch ships only `pytorch_model.bin` (pickle). We pin the
  Hugging Face conversion bot's PR revision `refs/pr/14` (`de19fe7db5162df5f3d8f0b41321c0267288fd74`)
  and load its `model.safetensors`. Before pinning, we loaded `main`'s `pytorch_model.bin` with
  `torch.load(weights_only=True)` (no code execution) and compared it with the PR's file: all
  210 tensors are identical. The file's SHA-256
  (`57cbd0cad054ba5be8d4c6965b836e132f029edbbe3ed9c5bc9ef4fe1c40c34e`) is pinned, so a
  download that differs fails.
- **Guards and baselines** are pinned the same way: ProtectAI-v2 (`90c9989`), Prompt Guard 2
  (`a8ded8e`, Llama 4 license, gated), PIGuard (`dd78b24`, ADR-0007), Sentinel v2 (`05ff9bf`,
  license tagged only as "other": read before use), the SONAR-lite NLI model (`6f5cf0a`),
  Meta-SecAlign-8B (`fb9b039`, gated) and DataFilter (`f1841dd`).
- **Environments.** `gen` is vLLM 0.30.0, whose model registry includes every architecture
  above (Llama, Qwen3, Qwen3.5, Mistral3, Gemma4, GptOss). `piarena` pins PIArena at
  `8bd7a89e4a88d64b8354d9aa80a684923be6b795` (MIT) with the same vLLM. Both locks are hashed,
  for Linux x86_64 and Python 3.12. The Apptainer base images are pinned by digest.
- **Citations.** The Llama 3, Qwen3, C-Pack (BGE) and gpt-oss entries are arXiv's own exports;
  Gemma 4, Qwen3.5 and Mistral Small 3.2 have no paper and are cited by their model cards at
  the pinned revision.

**Family separation, as implemented.** The test enforces that D's family (Gemma) differs from
every generator, judge candidate and the discontinuity LM, and that no single model serves two
of those roles. Read strictly, "D ≠ generators ≠ judge ≠ discontinuity LM" would also forbid
the Qwen3-4B judge candidate sharing the Qwen family with G2 and the discontinuity LM. PLAN §6
names Qwen3-4B as a candidate anyway, so we read the rule as above. If the bake-off picks
Qwen3-4B, the report states the shared family with G2 as a limitation.

Still open: the judge winner (Oct 14). Llama 3.1, Prompt Guard 2 and Meta-SecAlign-8B are
gated; access was approved on the platform owner's account (ADR-0007 follow-up), and each
member who downloads them needs their own approval.
