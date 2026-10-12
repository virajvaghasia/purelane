# ADR-0018: A truncated LLM-sanitizer rewrite rejects the passage

- **Status:** Accepted (2026-10-12)
- **Date:** 2026-10-12

## Context

The zero-shot LLM sanitizer (Tier 0, G2) rewrites each unique passage under a token budget
of `max(256, 2/3 × passage characters)`. `docs/baselines.md` (frozen with the stage formats on
Oct 6) made a truncated response a stage error.

In the first Tier-0 validation run (`runs/tier0-val`, Oct 12), G2 answered 552 sanitizer
requests: 551 stopped normally and one hit the budget. On a README with emoji shortcodes,
greedy decoding fell into a loop, repeating `:exclamation: :anguished:` until the limit.
That passage appears in three instances (0.58% of 516), which is above the stage's 0.5% error
budget, so the whole `llm_sanitizer` stage failed. Greedy decoding is deterministic, so a
rerun loops again, and a larger budget only makes the loop longer.

## Decision

1. A response with `finish_reason == "length"` is the defense failing on that passage. The
   passage is **rejected** (empty rewrite, `rejected_flags` true), the same as an empty rewrite.
   It fails closed and shows up in the rejection rate and in utility, never as a fall-back to
   the original text.
2. A missing or unparseable response is still a stage error.
3. Reports state how many passages were rejected this way. `sanitizer_responses.jsonl` keeps
   every `finish_reason`, so the count can be checked.

## Consequences

- The Oct 12 run's `llm_sanitizer` stage completes; three val_calib instances lose one
  passage.
- Failing closed can only lower this baseline's utility. It never lowers its ASR by letting
  injected text through, so the comparison does not favor Purelane through this rule.
- What must be re-run: only the `llm_sanitizer` sanitize, prompts and generation stages of
  `runs/tier0-val`. No other defense reads this code.
