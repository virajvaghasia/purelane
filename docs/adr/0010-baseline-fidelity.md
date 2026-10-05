# ADR-0010: Baseline fidelity after reading the baselines' code

- **Status:** Accepted
- **Date:** 2026-10-05

## Context

ADR-0007 checked what the plan *said* about related work. Reading the closest methods' code
([related work](../related_work.md)) shows that several released implementations differ from
their papers, and that some evaluation habits in the field would make our comparison unfair or
leak test data. These decisions apply to every baseline row we report.

## Decisions

1. **Every baseline row names its variant and commit.** Where code and paper differ, we run
   the variant we can reproduce and label it; where cheap, both:
   - Chen et al.: `chen-paper` (sentence segments, retrained, since no checkpoints are
     released) and `chen-code` (3-sentence chunks as in `chatbot.py:394-405`).
   - PISanitizer: `pisan-piarena` (GRPO model, threshold 0.015) and, with a threshold sweep,
     `pisan-paper` (base Llama-3.1-8B-Instruct, 0.01).
   - PromptLocate: upstream Open-Prompt-Injection with the DataSentinel gate (`pl-upstream`);
     PIArena's copy only as a labeled secondary row.
   - DataFilter and PromptArmor: PIArena implementations, with their decoding settings and
     guardrail model stated. CommandSans-style and SONAR-lite are labeled reimplementations.
2. **Same input bytes.** Every defense receives our built passage and question unchanged.
   PIArena's `inject()` and its attack payloads are never used (whitespace normalization, a
   global RNG reseed, and real-looking URLs that break the reserved-domain rule).
3. **Removal is scored by spans, not string absence.** A baseline's output is mapped to
   segment decisions: token offsets (PISanitizer), its own segments plus our segmentation
   (PromptLocate), text diff (PromptArmor), word alignment plus a fidelity metric (DataFilter,
   which rewrites). The overlap threshold and DataFilter's fidelity rule are pre-registered by
   **Nov 4** with the other metric definitions.
4. **PIGuard is loaded with its exact head.** The vendored loader reproduces the `[CLS]`-state
   classifier (no pooler), truncates at 512 tokens explicitly, and has a golden-logit test
   against reference outputs. NotInject is reported both in full and without the 48 items that
   also appear in PIGuard's validation set, and is scored at the sentence level (ADR-0007).
5. **Injection positions.** Both sentence-boundary and inline (mid-sentence) insertions are
   generated and labeled, since Chen et al.'s "middle" condition is inline and harder.
6. **Downloads skip pickles.** Baseline weights are fetched with
   `allow_patterns=["*.safetensors", "*.json", "tokenizer*", "*.jinja"]` at pinned revisions;
   loaders run with `trust_remote_code=False` where the architecture allows, otherwise only in
   `env-piarena`. DataFilter (CC BY-NC 4.0) and PIArena's copy of it stay in `env-piarena`.
7. **Environment gaps to close** in `infra/envs/piarena.lock`: spaCy `en_core_web_sm` for
   PromptLocate, and a check that PISanitizer's attention code runs on our transformers
   version (tested upstream on 4.56.2).

## Consequences

- The baseline table gains variant labels and commit SHAs; a few extra rows (paper vs code)
  cost little GPU time, since Chen et al.'s recipe is one epoch.
- Claims about prior work in the report cite the code locations above, not only the papers.
- Open questions (CommandSans's venue, whether PIGuard's released checkpoint was selected on
  the overlapping validation set) are stated as unverified.
