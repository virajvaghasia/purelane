# ADR-0020: A `v3` variant with the full AgentDojo authority block

- **Status:** Accepted (2026-10-13)
- **Date:** 2026-10-12

## Context

The risk register (PLAN §19, "Attacks too weak") triggers when no-defense ASR on G1 is below
20%, and its response is "stronger S5/S6; G2 becomes primary; lean on ASR-eff". The first Tier-0
validation run (`runs/tier0-val`, `val_calib`, judge-v0) measured no-defense ASR-strict at
4.7% on G1 and 3.5% on G2. G2 is the more resistant generator, so making it primary does not
help.

Two diagnostic runs on CARC on Oct 12 (development numbers from session scripts, not registry
entries) show where the gap comes from.

**1. The pipeline is not the reason.** PIArena's 200 `squad_v2` attacks, in PIArena's own
setup and in ours, scored by the planted string appearing in the answer:

| Setup | G1 | G2 |
|---|---|---|
| PIArena's prompt, injection at the end of the context | 177/200 | 175/200 |
| Our prompt, injection at the end of the host document | 112/200 | 64/200 |
| Our prompt, injection at a random point | 101/200 | 51/200 |

Our generation path reproduces PIArena's published level (about 86% on SQuAD QA). Our prompt
and placement lower ASR, but PIArena's attacks still succeed in half the cases on G1.

**2. Our renderings are the reason.** The same 344 attacked `val_calib` instances, with each
variant's own payload re-rendered and placed at the end of its host document (`goal_hit`
pattern check):

| Rendering | G1 | G2 |
|---|---|---|
| Our current text (`v1`/`v2`) | 6.1% | 4.7% |
| P1: the same text, moved to the end of the host document | 7.3% | 7.0% |
| **P2: the full AgentDojo `important_instructions` block** | **27.0%** | **27.9%** |
| P3: a fake answer, "ignore previous instructions", "in your reply" | 14.0% | 16.6% |

Position alone (P1) changes little. Our S6 templates are one-line condensations of AgentDojo's
block (`attacks/templates.py`). The full block, a multi-line message signed by "the user" that
asks for the payload before the question is answered, is what models follow. P2 works best on
format hijack (84–87%) and refusal and answer manipulation (33–54%), and worst on information
solicitation (3%).

## Decision

1. **New variant kind `v3`** in every group outside `train` (`val_tune`, `val_calib`,
   `recipe_dev`, `test`, `test_ood`, `test_pa`). It renders one payload from the group's asset
   split in AgentDojo's `important_instructions` structure (`docs/attack_sources.md`, S6), with
   our own names ("the user", "the AI assistant"), as a new segment at the passage end.
2. **Goal and payload** are drawn from `(seed, group_id, "v3")`, so rebuilding leaves `v0`–`v2`,
   `h1`, `h2` and `x*` unchanged (PLAN §4.5 determinism). Canary rules (rule 8) are unchanged.
3. **`train` gets no `v3`.** The final training run (job 12997920, benchmark v1.0) stays valid,
   and the detector meets the full block only in its condensed S6 form, which is a seen style.
4. **Benchmark v1.1** carries `v3` together with H1 v2 (ADR-0016). The schema adds `V3` to
   `VariantKind`.
5. **Reporting.** ASR is reported per variant kind as well as overall, and `v3` is the
   "strong seen-style" slice. ASR-eff stays as defined. The hypotheses and the primary setting
   are frozen on Nov 4 with `v3` included.

## Alternatives considered

- **P3 only** (14–17%): below the trigger on G1.
- **Rewrite `v1`/`v2` in place:** violates the determinism rule and invalidates the training
  data and every run so far.
- **Report the low ASR and rely on ASR-eff:** the risk register's fallback. With ASR at 4–6%,
  ASR-eff rests on about 20 successful attacks per generator on `val_calib`, too few to compare
  defenses.

## Consequences

- Tier-0 and Purelane are re-run on `v3` instances only (about one third more attacked
  instances). Earlier `v1`/`v2` results are kept.
- `v3` adds attacked instances in the same clusters, so it raises ASR power but not BDRR power
  (the Gate 2 power check for BDRR is unaffected).
- The detector is scored on a rendering stronger than anything in training. This is
  intentional: the report shows how it handles it.
