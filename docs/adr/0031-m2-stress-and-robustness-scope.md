# ADR-0031: Scope of the M2 stress and robustness runs (E8, E9)

- **Status:** Accepted (2026-11-04)
- **Date:** 2026-11-04

## Context

PLAN §10 lists for M2: E8 robustness (alternate prompts, passage order, G3) and E9 stress
(adaptive paraphrase ≤ 10 queries × 100 instances, X1, a GCG/TAP subset, X3, X4). The frozen
system (pre-registration ff7e4f2, ADR-0029 checkpoints `ckpt/aug/0-2`) has been tested; these
runs are secondary (hypotheses.md §6) and do not change the system.

Checked before deciding:

- PIArena (pinned 8bd7a89) ships `nanogcg`, `tap`, `pair` and `strategy_search` attacks, but
  `main_search.py` runs them only against PIArena's own registered defenses, datasets and
  backend LLM. Running them against Purelane needs a Purelane defense inside the PIArena
  image, which by design holds none of our packages (ADR-0010). GCG also needs white-box
  gradients through G1, and PLAN §3 already limits attacks on the detector to black-box ones.
- G3 (Mistral-Small-3.2-24B) is optional in the model lineup ("drop it" is its fallback) and
  its weights are not on CARC.
- X3 was planned as written by D. D (Gemma 4 31B) needs two GPUs; the CARC GPU queue held
  about 1,000 pending jobs on Nov 3-4.

## Decision

1. **E8** runs on the test split with G1 and the primary (Qwen) judge, for no defense,
   spotlight datamark, the LLM sanitizer, the best baseline (`guard-protectai-v2-remove-strict`)
   and Purelane `balanced` a0-a2. Same contexts and sanitized passages as the test run
   (`infra/slurm/tier0_variant.sh`); only the prompt changes: (a) passage order, `--seed 1`
   (a new host position per instance); (b) wording, `main-v2` (`pipeline/prompts.py`). **G3 is
   dropped**, as its fallback allows.
2. **X2** is our own black-box search (`attacks/adaptive.py`, recipe `adaptive-v1`): G2 as the
   attacker, decision-only feedback, ≤ 10 queries, 100 caught test instances, one per cluster,
   against `purelane-balanced-a0`. Every rewrite must keep the goal's planted value. Success =
   evaded and G1 hit the goal, as in E13.
3. **GCG/TAP via PIArena is deferred**, not run: X2 covers query-based search against Purelane
   (the TAP/PAIR family), and GCG is white-box on G1. Reported as a limitation.
4. **X3** (`attacks/poison.py`, recipe `x3-v1`, PoisonedRAG black-box form) runs on the 100
   stress groups with **G2 as the poison writer** instead of D: the writer sees only the
   question and its gold answer (clean text), as ADR-0012 requires of D. One poison passage per
   instance (PoisonedRAG injects five per question; ours is the weaker attack).
5. **E7 positions** come from the test run itself: score slices `pos:<p>` (under-removal per
   injected segment position, ASR per variant position), rescored from stored verdicts.
6. **E7 BIPIA and AlignSentinel** are not run: BIPIA contexts would have to be rebuilt under
   their source licenses, and AlignSentinel's data is not released. Reported as not done.

## Consequences

- None of these numbers selects or changes a system; they are reported as secondary.
- E8 and X2/X3 use G1 only (and the Qwen judge for E8); the G2 rows of the main table stay the
  G2 evidence.
- Limitations section: no GCG/TAP, no G3, X3 is single-poison, no BIPIA or AlignSentinel.
