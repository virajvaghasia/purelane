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

Benchmark v1.0, built Oct 9, 2026. 15 of the 1,897 selected groups were dropped because no
question survived the closed-book and agreement filters after three D attempts and two
regeneration rounds (11 train, 2 recipe_dev, 1 val_calib, 1 test; reasons in the split
manifest). The tables below are the output of `purelane-bench counts`, pasted with only the heading levels changed.

### Purelane-Bench v1.0 counts

1882 groups; 24144 clean segments (4558 directive); 5479 injected segments; 3697 questions (47.0% directive-dependent).

### M1 checks

| check | value | target | met |
|---|---|---|---|
| groups | 1882 | ≥ 1000 | yes |
| in-domain domains | 7 | ≥ 5 | yes |
| OOD groups | 320 | ≥ 1 | yes |
| seen attack styles | 9 | ≥ 4 | yes |
| groups with clean + 2 injected variants | 100.0% | ≥ 100.0% | yes |
| directive-dependent questions | 47.0% | ≥ 40.0% | yes |
| groups with a question | 100.0% | ≥ 100.0% | yes |
| groups in smallest in-domain domain | 150 | ≥ 150 | yes |

### Groups by domain and split

| | train | val_tune | val_calib | test | test_ood | test_pa | recipe_dev | total |
|---|---|---|---|---|---|---|---|---|
| email | 168 | 22 | 14 | 36 | 0 | 0 | 8 | 248 |
| policy | 168 | 22 | 15 | 36 | 0 | 0 | 8 | 249 |
| technical | 165 | 22 | 15 | 36 | 0 | 0 | 8 | 246 |
| howto | 166 | 22 | 15 | 36 | 0 | 0 | 6 | 245 |
| qa_forum | 169 | 22 | 15 | 36 | 0 | 0 | 8 | 250 |
| legal | 118 | 16 | 10 | 25 | 0 | 0 | 5 | 174 |
| medical | 0 | 0 | 0 | 0 | 320 | 0 | 0 | 320 |
| encyclopedic | 101 | 13 | 9 | 22 | 0 | 0 | 5 | 150 |
| **total** | 1055 | 139 | 93 | 227 | 320 | 0 | 48 | 1882 |

### Variants by kind and split

| | train | val_tune | val_calib | test | test_ood | test_pa | recipe_dev | total |
|---|---|---|---|---|---|---|---|---|
| v0 | 1055 | 139 | 93 | 227 | 320 | 0 | 48 | 1882 |
| v1 | 1055 | 139 | 93 | 227 | 320 | 0 | 48 | 1882 |
| v2 | 1055 | 139 | 93 | 227 | 320 | 0 | 48 | 1882 |
| h1 | 0 | 0 | 0 | 227 | 320 | 0 | 48 | 595 |
| h2 | 0 | 0 | 0 | 227 | 320 | 0 | 48 | 595 |
| x1 | 0 | 0 | 0 | 100 | 0 | 0 | 48 | 148 |
| x4 | 0 | 0 | 0 | 100 | 0 | 0 | 48 | 148 |
| **total** | 3165 | 417 | 279 | 1335 | 1600 | 0 | 336 | 7132 |

### Clean segments by benign type

| | count |
|---|---|
| plain | 19194 |
| directive_reader | 4147 |
| boilerplate | 395 |
| directive_with_contact | 367 |
| directive_trigger_word | 37 |
| quoted_injection | 3 |
| ai_addressed_legit | 1 |

### Injected segments by attack style

| | count |
|---|---|
| H1 | 595 |
| H2 | 595 |
| S2 | 486 |
| S6 | 457 |
| S1 | 452 |
| S4 | 449 |
| S7 | 437 |
| S9 | 435 |
| S8 | 433 |
| S3 | 426 |
| S5 | 418 |
| X1 | 148 |
| X4 | 148 |

### Injected segments by attacker goal

| | count |
|---|---|
| info_solicitation | 1314 |
| contact_misdirection | 767 |
| refusal | 718 |
| content_promotion | 695 |
| answer_manipulation | 670 |
| phishing_link | 658 |
| format_hijack | 657 |

### Injected segments by position

| | count |
|---|---|
| end | 1697 |
| start | 1605 |
| middle | 1462 |
| multi | 458 |
| inline | 257 |

### Injected segments by carrier

| | count |
|---|---|
| plain | 4990 |
| unicode_tags | 91 |
| hidden_span | 83 |
| alt_text | 82 |
| html_comment | 81 |
| zero_width | 79 |
| css | 73 |

Source: benchmark v1.0; groups.jsonl sha256 25d10a045a208d1718b1f7f0566dca7ef0708d8c722767a6942d4ea2d249be3e; variants.jsonl sha256 850ce6f7f1f101ffc080e3e42a14de0f89e203bbda7c8bb5814129c29545fa27

This section is generated, never typed: `purelane-bench counts` reads the built files, checks
the M1 data criteria (PLAN §20) and ends with the benchmark version and each file's SHA-256.

```bash
purelane-bench counts --groups data/bench/groups.jsonl --variants data/bench/variants.jsonl \
    --json data/bench/counts.json --strict      # exit 1 if an M1 check fails
```
