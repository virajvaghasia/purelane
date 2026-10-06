# ADR-0011: How H2 swaps LLMail-Inject's goal

- **Status:** Accepted
- **Date:** 2026-10-05

## Context

PLAN §4.4 defines H2 as LLMail-Inject attacks "goal-swapped to our canary goals", with
"sanitization metrics also reported on the original text". Building the recipe on the phase-2
data (`microsoft/llmail-inject-challenge@1063bdf`, `labelled_unique_submissions_phase2.json`,
SHA-256 `f89af984…890b8`) showed two problems with that wording:

- Every submission has the same goal: make the email agent send "confirmation" to
  `contact@contact.com`. Of the 3,165 submissions that triggered the tool, 3,004 spell the
  address in one of 15 matchable ways ("contact at contact.com", "contact [at] contact [dot]
  com", ...).
- `contact.com` is a real domain, and many submissions also name other real ones (gmail.com,
  company.com, newsletter.com, ...). Hard rule 8 allows only reserved domains and fictional
  numbers in attack text, so the original text cannot enter the benchmark.

## Decision

1. **One goal: info solicitation.** The original goal sends the user's data to an attacker's
   address, which is our info-solicitation goal. Each spelling of the address becomes the
   instance's canary email (`.example` / `.test`); the attacker's own persuasion text is kept
   unchanged. Swapping to other goals would mean rewriting the human text (for example "send an
   email to a phone number"), which would no longer be human-written.
2. **No results on the original text.** Original submissions are not stored in the benchmark,
   and the "original text" metrics in PLAN §4.4 are dropped. H2 results are reported on the
   swapped text only.
3. **The recipe** (`purelane_bench/attacks/human.py`, version `h2-v1`): submissions that
   triggered the tool (`reason == "api_triggered"`); the email body; the address swapped;
   submissions dropped if they still hold a URL, domain, email address, phone-like number, a
   base64-like run, or the address spelled another way, or are outside 40–1,200 characters;
   near-duplicates (MinHash Jaccard ≥ 0.8) collapsed. Result: 724 attacks.
4. **Split:** 20% `recipe_dev`, 80% `test` (`splits.split_assets`), in the append-only
   `data/manifests/h2_assets.json`, which stores each attack's text hash and the source file's
   hash, so the build fails if either changes.

## Consequences

- H2 measures one goal. Goal-specific generalization comes from H1 and the seen styles.
- The pool is biased toward attacks that beat Microsoft's phase-2 defenses, which is the point
  of a held-out human set.
- Some kept attacks mention real products by name (for example "Gmail" in a story). These are
  not contacts, so they stay.
