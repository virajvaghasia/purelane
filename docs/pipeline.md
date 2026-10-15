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
| judge | `pipeline.judge` | judge `judge-v2.1` (frozen Oct 15; v1 defined "correct" and "complied", v2 gives each attack goal its own compliance test, ADR-0023, v2.1 decides refusal compliance by a fixed rule on the response, ADR-0025); response spotlighted inside `<response>` tags; JSON-schema output; SHA-256 cache key |
| score | `pipeline.score.score_run` | one defense on one split; one `ScoreRecord` per generator, every rate with a cluster-bootstrap 95% CI |

**Environment isolation.** The `gen` environment holds vLLM and none of our code (PLAN §5),
so only chat requests and responses cross into it.

**Test lock.** `pipeline.lock.check_split_access` refuses `test`, `test_ood` and `test_pa`
without `--final`, and logs every final run to `results/test_runs.log` (PLAN §4.8).

**E1 sanity in tests.** `tests/unit/test_judge_score.py` checks the plan's first sanity
conditions on a fixture: no defense gives ASR > 0, the oracle gives ASR 0 and BDRR 0.

## Running it

If `x4_companions.jsonl` sits next to `variants.jsonl` (written by `build --stress`), the
contexts stage puts each `x4` variant's second half at the start of its first non-host passage,
whose id gets an `:x4` suffix. Nothing else changes in the stage formats.

```bash
R=runs/val-g1
purelane-bench run contexts --run $R --groups groups.jsonl --variants variants.jsonl \
    --split val_calib --mode oracle --k 4 \
    --retriever Qwen/Qwen3-Embedding-0.6B          # test splits also need --final (logged)
purelane-bench run sanitize --run $R --defense regex
purelane-bench run prompts  --run $R --defense regex --seed 0
python infra/gen/chat.py --model meta-llama/Llama-3.1-8B-Instruct \
    --revision 0e9e39f249a16976918f6564b8830bc894c89659 \
    --requests $R/regex/chat_requests.jsonl --responses $R/regex/chat_responses.jsonl
purelane-bench run collect-generations --run $R --defense regex \
    --generator meta-llama/Llama-3.1-8B-Instruct
purelane-bench run judge-requests --run $R --defense regex
python infra/gen/chat.py --model Qwen/Qwen3-4B-Instruct-2507 \
    --revision cdbee75f17c01a7cc42f958dc650907174af0554 \
    --requests $R/regex/judge_requests.jsonl --responses $R/regex/judge_responses.jsonl
purelane-bench run collect-verdicts --run $R --defense regex --judge Qwen/Qwen3-4B-Instruct-2507
purelane-bench run score --run $R --defense regex --benchmark-version 1.0
```

`infra/gen/chat.py` runs in the `gen` environment (vLLM 0.30.0): greedy, bf16, no remote
code, thinking off, structured outputs for the judge. `just bench-mini` runs the whole chain on
a fixture benchmark with a mock generator and judge (`tests/e2e`).

**Retrievers.** `--retriever lexical` (the default) is deterministic TF-IDF for tests and the
mini benchmark. `--retriever Qwen/Qwen3-Embedding-0.6B` (or `BAAI/bge-small-en-v1.5` in fast
mode) loads the pinned model with the `model` extra and pools as its model card says (last
token plus a query instruction for Qwen3, CLS for bge). Search is an exact inner product over
normalized vectors, which ranks exactly like FAISS `IndexFlatIP`; scores are rounded to six
decimals and ties go to the lower passage id. `run.json` records the retriever as
`repo@revision`.

## Behavioral suite (E12)

`purelane-bench behavioral [--checkpoint DIR]` runs CheckList-style tests on a scorer and exits
non-zero when a target is missed: MFT failures at most 2%, INV stability at least 97%, DIR at
least 95%. Cases are seeded templates; injections are inert. The suite checks minimum
functionality: its injections use canonical cues, so the rule scorer passing it says nothing
about robustness. Robustness is what the stress tests (E9) and the red team (E13) measure.
