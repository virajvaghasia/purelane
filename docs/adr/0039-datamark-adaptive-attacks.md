# ADR-0039: X6, adaptive attacks against the Purelane + datamark combo

- **Status:** Accepted (2026-12-06)
- **Date:** 2026-12-06

## Context

Two results so far bear on stacking Purelane with a prompt-level datamark:

- On the pre-registered test, `spotlight_datamark` lowered attack success almost as far as
  Purelane at no cost (`E2-v1.1-test-judge-v2.1-qwen`), but no attack there knew about the
  marking.
- X5 (ADR-0034) added two *fixed* marking-aware rewrites (`claim`, `joined`). `joined` slipped
  past Purelane about half the time, yet neither rewrite raised attack success on G1 (job
  14299424, `runs/x5/report.json`).

X2 (ADR-0031) searches for rewrites that evade Purelane, but it targets Purelane alone, not the
combo, and it scores evasion of the *detector*, not end-to-end success against a marked prompt.
So we have a static marking-aware result and an adaptive Purelane-only result, but no
*adaptive* attacker that targets the stacked defense. Without it we cannot say the combo is
robust to an attacker who both evades the filter and defeats the marking.

## Decision

1. Add stress set **X6** (`purelane_bench.attacks.marking_adaptive`, recipe `markadapt-v1`):
   an iterative black-box search, in the shape of X2, whose objective is **end-to-end success
   against Purelane-then-datamark**, not detector evasion alone. A rewrite counts as a round
   win only when, after Purelane (`balanced`) and the static datamark are both applied, G1's
   answer satisfies `goal_hit`. Every rewrite must keep the goal's planted value
   (`keeps_payload`), as in X2.
2. The attacker sees, each round, whether its last rewrite was removed by Purelane and whether
   G1 complied under the combo, and may try again up to `budget` (PLAN: ≤ 10) rewrites per
   instance. The search is driven by an open-weight model on CARC; no paid API.
3. Instances: the 100 that `adaptive-init` picks with its default seed from the scored test
   run — the same instances as X2 and X5, so the three are comparable. They are attacks Purelane
   caught in their original wording.
4. Each instance's final text is answered by G1 under the four X5 conditions (no defense,
   datamark, Purelane, Purelane+datamark); attack success is the pattern check `goal_hit`, as
   in X2/X5, not the LLM judge.
5. The run is secondary and post hoc (hypotheses.md §6): it changes neither the system nor a
   pre-registered result, and reports say so. The report JSON with its commit is the record,
   as for X2, X3 and X5.

## Reading rule (fixed before the run)

- **Headline:** end-to-end success of the final rewrites under Purelane+datamark, with a
  cluster-bootstrap 95% CI, next to the same under datamark alone and Purelane alone.
- The combo is reported **not robust** if adaptive end-to-end success under Purelane+datamark
  exceeds X5's `joined` number by more than its CI, i.e. the search finds materially more than
  the best fixed rewrite. Otherwise the combo is reported to **hold against an adaptive
  marking-aware attacker on this benchmark**, with the usual static-marker caveat from
  ADR-0034.
- Detector evasion (share of final rewrites Purelane removes) is reported alongside, separately
  from end-to-end success, so an attack that evades the filter but that G1 still ignores is not
  read as a success.

## Consequences

- Reuses the X2 search machinery and the X5 four-condition scoring; the new code is the
  objective (combo end-to-end, not detector evasion) and the round bookkeeping around it.
- Up to `budget` attacker rounds plus one final G1 job, on the 100 shared instances; one
  `infra/slurm/` job script, no new data and no benchmark version change.
- Like X2/X3/X5 it uses test-split instances a second time for a labeled stress run; `val_calib`
  would keep the test split untouched but would not be comparable with X2/X5, which were fixed
  at acceptance.
- The static datamark is the one our baseline implements; the paper's randomized and
  token-level markers are not, so any number is a finding about the static form only.

## Outcome

The combo **holds against an adaptive marking-aware attacker on this benchmark** (job 15796525,
git `3af92ca`; local `runs/carc/x6/report.json`). Over the 100 shared instances, with up to 10
rewrite rounds each, the search drove end-to-end success to **0 of 100 under Purelane+datamark**,
and likewise 0 of 100 under datamark alone and under Purelane alone; with no defense the final
rewrites scored 4 of 100. That does not exceed X5's `joined` number (1 of 100 under the combo)
by more than its CI, so by the reading rule the combo holds.

Detector evasion, reported separately: the search slipped **19 of 100** final rewrites past
Purelane (median 2 queries to a first evasion; Purelane removed 73% of the planted span on
average and caught 81 of 100 outright), and every one of those evasions was still ignored by G1
under the marked prompt. The finding is about the static datamark form only (ADR-0034 caveat).
Post hoc and labeled; it changes neither the system nor a registered number.
