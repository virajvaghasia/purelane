# ADR-0030: Shortcut diagnostics, intervals on false-positive rates, and roadmap items

- **Status:** Accepted (2026-10-25)
- **Date:** 2026-10-25

## Context

`li2026surface` (ACL 2026) shows that trained prompt-injection defenses learn surface
shortcuts: **position bias** (benign text later in the input is rejected far more often),
**trigger-token bias** (one attack-like word in benign text raises false refusals by up to 50
points) and **topic generalization bias** (accuracy drops outside the training topics).
Purelane already found shortcuts of its own (canary values, ADR-0019; payload-free injections
and trigger words, ADR-0029), so each of the three should be checked, not assumed.

Two further gaps are methodological: Purelane's detector reads two sentences of context on
each side, but nothing tests whether it *uses* that context rather than just more text; and
false-positive rates on external sets (NotInject) are reported without an interval.

## Decision

1. **Position diagnostic** (`purelane-bench diagnose`, `eval/diagnostics.py`): each benign
   directive of a clean passage and each injected segment is moved to the start, the middle
   and the end of its passage and scored there; removal and catch rates per place, with
   cluster-bootstrap 95% CIs.
2. **Context placebo** (same command): every counted segment is scored in its own passage and
   with its neighbours replaced by another group's clean passage at the same index (a
   same-length control for "context or just more text"). Reported: AUPRC (injected against
   benign directives), catch rate and removal rate, real against placebo.
3. **Trigger tokens and topic shift** are covered by existing checks, named here so the
   report maps each bias to one: trigger tokens by NotInject (E7) and E12's directional
   cases; topic shift by `test_ood` and the stress slices.
4. **Intervals on rates from independent items:** NotInject reports a Wilson 95% interval for
   its FPR. Rates over benchmark passages keep the cluster bootstrap (PLAN §9).
5. All of this is **secondary and exploratory** (`research/final/hypotheses.md` §6): run on
   `val_tune` for every candidate before the freeze, and on `test` once with the frozen
   system. None of it selects a system, except where ADR-0029's rule already names NotInject.
6. **Roadmap, not in this release:** Purelane on tool descriptions and tool outputs of agent
   protocols (for example MCP tool poisoning), where planted instructions sit next to
   legitimate usage instructions, the same keep-or-remove problem. It needs its own
   benchmark slice and ADR.

## Consequences

- Each of the three shortcut types in `li2026surface` has a named check with a number.
- The diagnostics need one GPU job per checkpoint (val_tune, three placements plus one placebo
  pass per counted segment).
- A placebo that matches the real passage would mean the context window adds nothing, which
  would agree with the null ablations (hypothesis (b)); the report would say so.
