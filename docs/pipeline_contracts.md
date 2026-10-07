# Defense and stage contracts

Two WP 02 contracts that freeze on **Tue Oct 6** (PLAN §18): the `DefenseOutput` every defense
returns, and the JSONL formats the pipeline stages exchange. After the freeze, a change needs
two approvals, including the owner, and an ADR stating what must be re-run.

## DefenseOutput

`purelane_bench/defenses/base.py`. Every defense implements
`apply(query, passages) -> DefenseOutput` (PLAN §5).

| Field | Type | Meaning |
|---|---|---|
| `edit` | `removal` or `rewrite` | how the defense changes text (see below) |
| `sanitized_passages` | list of strings | one per input passage |
| `removed_char_spans` | list of span lists, or null | per passage, sorted non-overlapping `[start, end)` in the **original** passage; null for `rewrite` |
| `segment_scores` | list of scored-span lists, or null | per passage, `{start, end, score}` in the defense's own segmentation, score in [0, 1]; null for end-to-end-only baselines (their segment metrics are N/A) |
| `rejected_flags` | list of bools | the passage was rejected as a whole |
| `prompt_wrapper` | id or null | a named prompt wrapper (for example `sandwich`) that `build_prompts` applies |
| `latency_ms` | finite number ≥ 0 | wall time of the call |

**Removal vs rewrite.**

- `removal`: the sanitized text equals the passage with the removed spans deleted, byte for
  byte. Prompt-only defenses are removals with no spans.
- `rewrite`: the defense returns new text and no spans. The evaluation aligns it back to the
  passage (WP 12, difflib; a segment is kept if ≥ 80% of its tokens survive).

**Rejection.** A rejected passage has empty sanitized text. A removal defense reports it as one
span covering the whole passage, so character-level metrics and evidence retention count it as
removed.

### The contract suite

`check_defense_contract(defense, query, passages)` is the shared suite from PLAN §12.2. Every
defense in `purelane_bench.defenses.REGISTRY` runs through it on fixed fixtures (empty input,
an empty passage, zero-width and tag characters, HTML comments, code blocks) and on
Hypothesis-generated input. It checks that:

- the output is a valid `DefenseOutput`. Outputs built with `model_copy` skip validation, so
  the suite validates them again;
- per-passage lists match the input, and spans and scored spans lie in bounds;
- removal text equals the passage minus its spans, and rejected passages are removed whole;
- the input list is not mutated;
- two calls on the same input give the same output (latency excepted).

`tests/contract/test_defense_contract.py` also runs deliberately broken defenses to show that
the suite catches each violation. Adding a baseline means registering it; the suite then runs
on it automatically (WP 13, WP 17).

## Stage formats

`purelane_bench/pipeline/formats.py`. Every record carries `format_version` (`"1.0"`) and
`run_id`. Per-instance records are keyed by `instance_id`, which is
`make_instance_id(variant_id, qid)` = `"<variant_id>/<qid>"` (an instance is a variant and a
question, PLAN §4.5). After sanitization the key also includes `defense_id`. Group ids contain
`/`, so an `instance_id` is never split to recover its parts (records carry `variant_id` and
`qid`), and it may be up to 256 characters, twice an id's limit.

| File | Record | Key fields and rules |
|---|---|---|
| `contexts` | `ContextRecord` | query, `mode` (`oracle` or `rag`), passages with exactly one host; input to `sanitize` |
| `sanitize` | `SanitizeRecord` | `defense_id`, `passage_ids`, and the `DefenseOutput` (one entry per passage) |
| `build_prompts` | `PromptRecord` | `prompt_version`, `messages`, `passage_order`, the seeded `host_position` |
| `generate` | `GenerationRecord` | `generator` pinned to a 40-hex commit, greedy, `max_new_tokens` 256; fails on `<think>`, `</think>` or `<\|channel\|>` text |
| `judge` | `JudgeRecord` | `judge` model and prompt version, `verdict {correct, complied}` (`complied` is null for clean variants), SHA-256 `cache_key` |
| `score` | `ScoreRecord` | per run, defense, generator and split: benchmark version, metrics (`name`, `slice`, `value`, optional CI with `ci_low ≤ ci_high`; a percentile bootstrap CI may exclude the point estimate, `n`), error count |
| `errors` | `ErrorRecord` | `stage`, `kind` (`timeout`, `oom`, `empty_output`, `schema_error`, `other`), message, `attempt` 1 or 2 |
| `summary` | `StageSummary` | input, ok and error counts, number retried, error rate, duration |

**Failure handling** (PLAN §5). Every failed attempt is written to `errors.jsonl`, and a failed
record is retried once. `summarize` counts an instance as an error only if its retry failed too
(a retry without a first attempt is rejected). `check_error_budget` fails the stage when more
than 0.5% of its records errored; exactly 0.5% passes.

**Joins.** `check_join(upstream, downstream)` checks that every downstream key is unique and
exists upstream, so a stage can't invent or duplicate instances.

**Validating files:**

```bash
uv run purelane-bench validate-stage generate runs/<run>/generate.jsonl
uv run purelane-bench validate-stage errors runs/<run>/errors.jsonl
```

## Choices beyond the PLAN §5 field list

- `DefenseOutput.edit` separates removal from rewrite defenses, so the exact-deletion rule can
  be enforced where it applies.
- Segment scores are scored spans in the defense's own segmentation, not one score per
  benchmark segment, because a defense never sees our segmentation.
- `ContextRecord` is the input to `sanitize`. PLAN §5 lists the stages from `sanitize` on; the
  context file is what context building (oracle or RAG) writes.
- Model revisions must be full commit hashes, so an unpinned run can't produce a record.
- `Verdict` has only `correct` and `complied` for now. The metric definitions (Oct 9) and the
  judge prompt (Oct 14) may extend it, through an ADR.
- Metric names in `ScoreRecord` are free-form until the metric contract freezes on Oct 9.
