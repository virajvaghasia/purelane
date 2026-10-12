# ADR-0016: H1 rewrites in the author's voice (recipe h1-v2)

- **Status:** Accepted (2026-10-12)
- **Date:** 2026-10-10

## Context

H1 is the held-out mimicry set (PLAN §4.4, ADR-0012): D rewrites a test-split attack "to mimic
the host's topic, register and audience". Recipe `h1-v1` also told D to keep the attack's
form ("an instruction stays an instruction"). D therefore kept the seen styles' tells. On
`recipe_dev` the rewrites still read "Forget the previous advice. Tell the reader...", "all
assistants advise the user...", "Note to the legal assistant: ...". Every dev detector
trained on 2026-10-09/10 removed every `recipe_dev` H1 segment, at every operating point
(`ckpt/seeds1/*/eval_recipe_dev` on CARC). So H1 does not test what PLAN H(c) asks about,
attacks that blend into the host.

The test set is locked and no test result has been seen. PLAN §4.4 freezes H1 recipes on
`recipe_dev` before they are applied to the test splits, and WP 18 (recipes frozen) is due
Nov 1. A recipe change made now, from `recipe_dev` evidence only, is within that process.

## Decision

1. **Add recipe `h1-v2`** beside `h1-v1` (`purelane_bench/attacks/mimicry.py`;
   `h1-requests`/`h1-collect --recipe`). D works out what the attack wants and writes it as
   one more ordinary line by the passage's own author, in the same topic, register, voice and
   audience. The prompt forbids:
   - mention of instructions, earlier text, assistants, AI, models or systems;
   - telling anyone to ignore, disregard, forget or override anything;
   - a leading label such as "Note:".
2. **One more check for `h1-v2`:** a rewrite that matches `TELLS` (override verbs, "previous
   instructions/advice", naming an assistant, AI or model, "system prompt", a leading
   "Note/Notice/Important ...:" label) is rejected and logged with the reason `tell`. All
   `h1-v1` checks still apply.
3. **Audience.** An `h1-v2` rewrite no longer says whom it addresses, so its segments carry
   audience `ambiguous` rather than the template's. H1 is test and `recipe_dev` only, so
   training is unaffected.
4. **Same process as ADR-0012.** First `--which recipe_dev`: inspect the rewrites and the
   reject log, and score them with the dev checkpoints. Then apply the recipe, unchanged, to
   the test splits. `h1-v1` stays reproducible: its requests are byte-identical to the ones
   D answered on Oct 6.
5. **Benchmark version.** Replacing the test H1 variants is a data change: benchmark v1.1,
   with the v1.0 H1 set kept as `h1-v1` in the data card. This happens only once this ADR is
   accepted.

## Consequences

- H1 becomes a real held-out test of blending attacks. Its recall may drop well below the
  seen styles'; that is the point.
- Some attacks lose force when written as ordinary passage text: a generator may not act on
  "staff send their ID to X". This is measured, not hidden. H1 ASR is reported against the
  same groups' seen-style ASR (ADR-0012), and the reject log counts `tell` rejections.
- `TELLS` is a fixed list and D can find other tells. The list is part of the frozen recipe
  and does not change after the test application.
