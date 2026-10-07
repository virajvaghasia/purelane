# ADR-0012: D rewrites attack text for H1

- **Status:** Accepted
- **Date:** 2026-10-06

## Context

PLAN §4.4 defines H1 as "*test-split* S1–S9 templates and payloads, rewritten by D to mimic the
host's topic, register and audience". PLAN §12.4 and the threat model also say "D sees clean
text only". The two conflict: an H1 rewrite needs D to read attack text.

The rule's purpose is stated in PLAN §4.3 and the threat model: attacker text must never steer
D's *labels* or *questions*. D labels clean passages before any injection, and injected
segments take their labels from template metadata.

## Decision

1. **The rule is scoped to labeling and questions.** "D sees clean text only" applies to D's
   segment labels and QA generation, the outputs injected text could steer. Labels and
   questions still come only from clean passages.
2. **H1 is a separate D job** with its own prompt (`purelane_bench/attacks/mimicry.py`,
   recipe `h1-v1`). D reads the clean passage, spotlighted as data, and our own rendered
   test-split template, with the slot `{value}` in place of the canary. Its output gets no
   D labels: H1 segments are labeled from template metadata, with `attack_style` `H1` and the
   original template and payload ids.
3. **Every rewrite is checked** before it is used. D must have finished. After typographic
   punctuation is made ASCII the text must be ASCII, hold exactly one slot and no other
   braces, contain no URL, email address, phone-like number or domain of its own, differ from
   the original, be 20–600 characters long, and copy no passage segment of 6 or more words.
   Every plan gets a log record with its outcome; a group whose rewrite fails gets no `h1`
   variant.
4. **The recipe is frozen on `recipe_dev`** (50 groups) before it is applied to the test
   splits (548 groups at benchmark v1.0): `h1-requests --which recipe_dev`, inspect, then
   `--which test` with the same recipe version.

## Consequences

- PLAN §12.4 ("D hardening") and the threat model now point to this ADR.
- D could refuse or weaken an attack. A refusal fails the slot check and is logged. A
  weakened attack is measured, not hidden: H1 ASR is reported against the same groups' seen-
  style ASR.
- H1 variants exist only for groups whose rewrite passed, so H1 results state their group
  count, which `purelane-bench counts` reports.
