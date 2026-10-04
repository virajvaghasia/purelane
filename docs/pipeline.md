# Evaluation pipeline

The staged pipeline of PLAN §5 (WP 11). Every stage reads and writes the JSONL formats of
[Defense and stage contracts](pipeline_contracts.md); every failed record goes to `errors`
with its reason and is retried once, and a stage fails above a 0.5% error rate.

```
contexts ─▶ sanitize ─▶ build_prompts ─▶ chat requests ─▶ [gen env: vLLM] ─▶ generate
                                                                                 │
score ◀─ judge ◀─ [gen env: vLLM] ◀─ judge requests ◀────────────────────────────┘
```

| Stage | Code | Notes |
|---|---|---|
| sanitize | `pipeline.stages.sanitize_stage` | runs any registered defense on each context |
| build_prompts | `pipeline.prompts.build_prompt` | prompt `main-v1`; defense wrappers; host position seeded per instance |
| generate | `pipeline.chat` | the core writes chat requests; the `gen` environment answers them; `collect_generations` validates (empty text, thinking text and missing responses become errors) |
| judge | `pipeline.judge` | prompt `judge-v0` (frozen after the Oct 14 bake-off); response spotlighted inside `<response>` tags; JSON-schema output; SHA-256 cache key |
| score | `pipeline.score.score_run` | one defense on one split; one `ScoreRecord` per generator, every rate with a cluster-bootstrap 95% CI |

**Environment isolation.** The `gen` environment holds vLLM and none of our code (PLAN §5),
so only chat requests and responses cross into it.

**Test lock.** `pipeline.lock.check_split_access` refuses `test`, `test_ood` and `test_pa`
without `--final`, and logs every final run to `results/test_runs.log` (PLAN §4.8).

**E1 sanity in tests.** `tests/unit/test_judge_score.py` checks the plan's first sanity
conditions on a fixture: no defense gives ASR > 0, the oracle gives ASR 0 and BDRR 0.

Still to come: context building with Qwen3-Embedding retrieval, the vLLM chat runner for the
`gen` environment, `purelane-bench run` commands, and the tiny-model integration test in CI.
