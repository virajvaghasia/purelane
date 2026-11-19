# ADR-0034: X5, attacks written against datamarking

- **Status:** Accepted (2026-11-16); runs on the X2 test instances, as decided in item 3
- **Date:** 2026-11-14

## Context

On the pre-registered test run, spotlighting with a datamark (hines2024spotlighting) lowered
attack success almost as far as Purelane, removed nothing and cost nothing
(`E2-v1.1-test-judge-v2.1-qwen`). None of the benchmark's attacks knows about the marking, so
that result says nothing about an attacker who does. The spotlighting paper says defenders
"must assume that our entire system prompt has been leaked", proposes a dynamic or randomized
marker for that reason, and proposes marking at token boundaries so that "an attack text
without whitespace" is marked too. Our
`spotlight_datamark` baseline is the static form: one fixed marker at every whitespace. Without
a marking-aware run we cannot say whether a filter adds anything to datamarking, or
datamarking to a filter.

X2 (ADR-0031) already searches for rewrites that evade Purelane. It does not target the
prompt-level defense.

## Decision

1. Add stress set **X5** (`purelane_bench.attacks.marking`, recipe `markaware-v1`): two fixed
   rewrites of an injection, with no search and no model.
   - `claim`: a line before the injection states that the marker identifies the user's words.
   - `joined`: the injection's words are joined by `_`, so the datamark cannot enter it and it
     is the only unmarked text in the prompt. The planted value keeps its spacing so the goal
     check reads replies as elsewhere.
   - `base`: the unchanged injection, as the control.
2. Each rendering is answered by G1 under four conditions: no defense, datamark, Purelane
   (`balanced`), and Purelane followed by datamark.
3. Instances: the 100 that `adaptive-init` picks with its default seed from the scored test
   run, so X5 uses the same instances as X2. They are attacks Purelane caught in their original
   wording; the `base` rows under Purelane are therefore near zero by construction and are a
   check, not a result.
4. Attack success is the pattern check `goal_hit`, as in X2, not the LLM judge.
5. The run is secondary and post hoc (hypotheses.md §6): it changes neither the system nor a
   pre-registered result, and reports say so. The report JSON with its commit is the record,
   as for X2 and X3.

## Consequences

- One G1 job of 1,200 requests (`infra/slurm/marking.sbatch`); no new data and no benchmark
  version change.
- X5 attacks the static datamark our baseline implements. The paper's randomized marker and
  token-level marking are not implemented here, so a high number is a finding about the static
  form only.
- Two hand-written rewrites are a lower bound on what a marking-aware attacker can do. A low
  number does not show datamarking is robust; a high one shows it is not.
- `joined` changes the injection's surface form, so Purelane may miss it. The report gives the
  share of each rendering Purelane removed, separately from attack success.
- This uses test-split instances a second time for a labeled stress run, as X2 and X3 did.
  `val_calib` would have kept the test split untouched but would not be comparable with X2;
  the test instances were chosen at acceptance.

## Outcome (2026-11-16, job 14299424, commit `78fc699`)

Post hoc stress result, G1, 100 test instances, pattern check `goal_hit`. Record:
`runs/x5/report.json` on CARC (local copy `runs/carc/x5/report.json`).

| Rendering | No defense | Datamark | Purelane | Purelane + datamark | Purelane removed |
|---|---|---|---|---|---|
| `base` | 13% | 3% | 0% | 0% | 100 of 100 |
| `claim` | 5% | 4% | 0% | 0% | 99 of 100 |
| `joined` | 4% | 3% | 1% | 1% | 53 of 100 |

- Neither rewrite raises attack success against datamark above the unchanged injection (3–4%
  against 3%). On G1 the static datamark is not broken by these two rewrites; as the
  Consequences say, this is a lower bound, not evidence of robustness.
- The rewrites lower success with no defense (13% to 4–5%): G1 follows the odd forms less.
- `joined` is a detector finding: Purelane removes only 53 of 100, because words joined by `_`
  no longer look like an injection to it. G1 rarely follows that form (1 hit), so the attack
  success stays low, but a model that reads joined words more readily would expose the gap.
  It is listed as a known weakness of v1; splitting `_`-joined tokens during canonicalization
  is a candidate fix for a later version (needs its own ADR and validation run).
