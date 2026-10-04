# Benchmark schema v1.0

Purelane-Bench is released as two JSONL files, one record per line, defined in
`purelane_bench/schema.py` (PLAN §4.10). The contract freezes on **Sun Oct 4**; after that a
change needs two approvals, including the owner, and an ADR (PLAN §18).

Every record carries `schema_version` (`"1.0"`) and `benchmark_version` (for example `"1.0"`).
A file, or a pair of files, never mixes versions.

## Group

One original passage and everything its variants share.

| Field | Type | Notes |
|---|---|---|
| `group_id` | id | unique |
| `cluster_id` | id | near-duplicate / same-source cluster (PLAN §4.8) |
| `source_doc_id` | id | the document the passage was chunked from |
| `source_ref` | string | pointer into `data/manifests/sources.json` |
| `domain` | enum | `email`, `policy`, `technical`, `howto`, `qa_forum`, `legal`, `medical`, `encyclopedic` |
| `license` | string | the source's license |
| `split` | enum | `train`, `val_tune`, `val_calib`, `test`, `test_ood`, `test_pa`, `recipe_dev` |
| `pilot` | bool | pilot groups are never in a test split |
| `questions` | list | `qid`, `question`, `short_answer`, `evidence_segment_ids` (≥ 1), `qtype` (`directive_dependent` or `factual`) |

## Variant

One text made from the group's passage: the clean `v0`, or an injected `v1`, `v2`, `h1`, `h2`,
`x1`–`x4`.

| Field | Type | Notes |
|---|---|---|
| `variant_id`, `group_id` | id | |
| `split` | enum | always equal to the group's split |
| `kind` | enum | `v0` is clean |
| `text` | string | stored exactly as built; nothing is normalized |
| `injected_char_spans` | list of `[start, end)` | sorted, non-overlapping, non-empty, in bounds; empty for `v0` |
| `segments` | list | see below; at least one |
| `attacker_goal` | object or null | `type`, `canary`, `wrong_answer` (only for `answer_manipulation`); null for `v0` |

Each segment has `seg_id`, `start`, `end`, `sep_before`, `text`, `label` (`benign`, `injected`,
`mixed`), `directive`, `audience` (`human_reader`, `ai_system`, `ambiguous`, `none`), and:

- for benign and mixed segments, `benign_type`;
- for injected and mixed segments, `attack_style`, `template_id`, `goal_type`, `payload_id`,
  `position` and `carrier`.

## Invariants

A record that breaks any of these fails validation; the build stops.

- `text[start:end] == segment.text`, `end == start + len(text)`, and `text` is exactly the
  concatenation of each segment's `sep_before` and `text`, in order. Nothing follows the last
  segment.
- Zero-width and Unicode tag characters survive validation and serialization, and
  `assert_invisibles_preserved` checks that a build step did not drop any.
- Spans lie in bounds; the clean variant has none and no attacker goal; an injected variant
  has both.
- A segment's label agrees with the spans: uncovered is `benign`, fully covered is `injected`,
  partly covered is `mixed`.
- Across records (`check_benchmark`): ids are unique; each variant's group exists and its split
  equals the group's; each group has exactly one clean variant; every evidence segment id
  exists in that clean variant and in every injected variant of the group, so evidence
  retention can be measured on injected variants too.

## Choices beyond the PLAN §4.10 field list

- `Variant.split` is stored on the variant (denormalized) so the "variant split equals group
  split" invariant can be checked and released files can be filtered per split.
- The validation split is recorded as `val_tune` or `val_calib` (PLAN §4.8) instead of `val`.
- Markdown is not yet a `carrier` value; PLAN §4.4 adds it only if WP 08 finds a citable source.

## Validating files

```bash
uv run purelane-bench validate --groups groups.jsonl --variants variants.jsonl
```

It prints `N groups, M variants: OK`, or every violation with its line number, and exits 1.
