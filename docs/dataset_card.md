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
