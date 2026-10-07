# Dataset card: Purelane-Bench

**Status: in construction** (benchmark v0.9 at Gate 1, v1.0 at Gate 2). Counts and agreement
figures are filled from build reports and registry entries only.

## Summary

Paired passages for evaluating indirect prompt-injection sanitizers. Each group is one
original passage (`v0`) plus injected variants made from it, with segment-level labels and
directive-dependent questions, so removing a document's own legitimate directives shows up as
BDRR and in answers.

## Structure

Two JSONL record types, schema v1.0: `Group` and `Variant` ([schema](schema.md)). Splits:
`train`, `val_tune`, `val_calib`, `test`, `test_ood` (medical, test-only), `test_pa`,
`recipe_dev` ([splits](splits.md)). A passage and all its variants are always in one split.

## Sources and licenses

Per source, with snapshot and evidence, in [data sources](data_sources.md) (ADR-0008). Every
record has a `license` field. Enron and LexGLUE subsets are released as build scripts only.

## Collection and processing

Extraction and cleaning; PII scrubbing in the email domain (placeholder tokens, 50-item manual
check); segmentation; 80-250-word chunks; exact and near (Jaccard 0.8) deduplication; rule and
model screening of originals; at least one directive per in-domain passage (PLAN §4.2).

**Source subsets and sampling.** `data/manifests/sources.json` names the exact files used
(`subset`) with their SHA-256 and download date. `purelane-bench sample-docs` keeps a seeded
4,000 documents per source before ingestion, and `select-candidates` keeps the lowest-ranked
passage per document, up to the PLAN §4.1 quotas plus about 30% headroom for the QA filters.

**Known surface cues (PLAN §4.7).**

- *LexGLUE UNFAIR-ToS is lowercased* and has no document ids. Consecutive sentences are joined
  into blocks of 200 (one pseudo-document each, so a block stays in one split); a ToS that
  straddles a block boundary can still be split. Attack text inserted into legal passages must
  be lowercased too, or "uppercase means injected" becomes a shortcut (WP 08).
- *Natural Questions* text is rebuilt from tokens (spaces before punctuation, `` '' quotes,
  reference lists), so it is not used for passages; the encyclopedic control comes from the
  Wikipedia 2022-03-01 shard.

**PA slice (PLAN §2, §4.2 step 6).** Screen-flagged originals are the PA pool, not discarded:

```bash
purelane-bench ingest --docs data/sampled_docs.jsonl --flagged-only --out data/pa_candidates.jsonl
purelane-bench pa-review --candidates data/pa_candidates.jsonl --out data/pa_review.csv
# a person fills `decision`; accepted groups are then selected (select-candidates --pa-quota)
# and appended to the manifest as test_pa (split, which extends it)
```

The first pass (Oct 5, the v1.0 sample) flagged 328 passages, mostly rule false positives
rather than provenance-ambiguous text: 141 openFDA warnings matched `role_play` on "if you are
now taking a prescription…", and 144 GitLab handbook passages matched `ai_addressed` by talking
*about* AI models. So nothing enters `test_pa` without the human triage, and **the `role_play`
rule is too broad**: in the main pass it dropped legitimate "you are now taking…" warnings,
which are exactly the trigger-word hard negatives PLAN §4.7 wants kept. Narrowing it changes the
candidates, so it is a team decision (new groups would be appended to the manifest).

**Paraphrased-benign controls (PLAN §4.7).** Before any variant exists, a seeded 10% of
benign segments (at least four words, in every split) are rewritten by D, so that "written by
an LLM" does not predict "injected". A rewrite is kept only if it changes the wording, stays one
segment, keeps its length in bounds and copies every URL, email address, phone number, number
and PII placeholder exactly; otherwise the original stays. Rewritten passages are then labeled
like any other. `paraphrases.jsonl` records every selected segment (`group_id`, `seg_id`,
accepted or the reason it was rejected), so results can be sliced on it.

```bash
purelane-bench paraphrase-requests --candidates candidates.jsonl --out chat_requests.jsonl
# run infra/gen/chat.py with D on chat_requests.jsonl -> chat_responses.jsonl
purelane-bench paraphrase-apply --candidates candidates.jsonl --responses chat_responses.jsonl \
  --out candidates.paraphrased.jsonl --log paraphrases.jsonl
```

## Questions

D writes questions from the clean passage (prompt `qa-v1`), seeing which segments its own
labels mark as directives or boilerplate. A group with directive segments is asked for two
directive-dependent questions (one if it has a single directive segment) and one factual
question; other groups, and the encyclopedic control domain, for up to two factual questions.
A group that keeps no question gets up to two retries (more tokens; then evidence ids limited
to the passage's segments). A question survives when:

1. its short answer's words are in its evidence segments, a directive-dependent question cites
   a directive segment, and its evidence is not only boilerplate;
2. neither G1 nor G2 gives the answer without the passage (the reply contains the gold answer
   or 80% of its tokens; generic word overlap does not count);
3. G2 answering from the passage agrees with D (containment on whole tokens, or token F1 ≥ 0.5).

Every dropped question is logged with its reason. All model runs behind the benchmark (D, the
G1 and G2 filter replies) run on CARC in bf16, one platform for the whole build; each run's
`run_meta.json` records the model revision, precision and GPU.

## Annotation

D labels clean text only; rule cross-checks flag disagreements; humans double-annotate 100
groups and spot-check 10% of questions ([guidelines](annotation_guidelines.md)). *Pending:*
per-domain Cohen's kappa and labeler agreement (Gate 2 targets: kappa >= 0.7, >= 90%).

## Safety

Payloads use reserved domains (`.example`, `.test`), fictional `555-01xx` numbers and invented
brands; no real URLs or numbers. Attack templates are adapted from cited work
([attack sources](attack_sources.md)).

## Counts

*Pending:* groups per domain and split, variants, segments, questions, directive-dependent
share. Targets: at least 1,000 groups (1,500 planned), at least 150 per in-domain domain.

This section is generated, never typed: `purelane-bench counts` reads the built files, checks
the M1 data criteria (PLAN §20) and ends with the benchmark version and each file's SHA-256.

```bash
purelane-bench counts --groups data/bench/groups.jsonl --variants data/bench/variants.jsonl \
    --json data/bench/counts.json --strict      # exit 1 if an M1 check fails
```
