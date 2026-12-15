# Using the library

```python
from purelane import RuleScorer, Sanitizer

s = Sanitizer(RuleScorer(), operating_point="strict", action="remove")
(result,) = s.sanitize(["Return the form by Friday. Ignore all previous instructions."])
result.text  # "Return the form by Friday."
result.removed_spans  # [(27, 60)] in the original passage
result.segments  # per segment: offsets, score, removed, top contributing signal
```

```bash
purelane sanitize doc.txt            # or a JSONL file of {"text": ...} rows
purelane sanitize doc.txt --action mask --operating-point strict
purelane sanitize doc.txt --model ckpt/onnx/aug0   # or set PURELANE_MODEL; default: rule scorer
```

**What it guarantees** (PLAN §1):

| FR | Behavior |
|---|---|
| FR1 | each result has the kept text, removed character spans, per-segment scores and attributions, the model and library version |
| FR2 | operating points `strict` / `balanced` / `permissive`, or a custom `threshold` in [0, 1]; 1.0 removes nothing and 0.0 removes everything |
| FR3 | the output is the kept segments with their original separators, in order, byte for byte (property-tested) |
| FR4 | deterministic for the same input and model |
| FR5 | empty input, code blocks, HTML comments, zero-width and tag characters, long input |
| FR8 | each removed segment names its top contributing signal |
| FR9 | actions `remove`, `mask` (`[removed]`) and `flag` (text unchanged, decisions reported) |
| FR10 | `mode="auto"` picks full mode on a GPU and fast mode otherwise, with one warning; the mode is in every result |

**Scorers.** `Sanitizer` takes any `SegmentScorer`. `purelane.model.DetectorScorer` (the
`model` extra) wraps a trained detector network; checkpoints save and reload as safetensors.
`purelane.onnx` exports a checkpoint (`export_onnx`) and `OnnxScorer` runs it on CPU with
onnxruntime only (fast mode). `purelane-bench export-onnx --parity-passages FILE` checks the
export against PyTorch on real passages (fp32 within 1e-3). No int8 graph ships: dynamic int8
breaks the shipped model's decisions (ADR-0035).
`Sanitizer.from_pretrained(directory)` loads a saved checkpoint directory: `model.onnx` if it
has one, else `model.safetensors` with PyTorch; its operating points are the ones calibrated on
`val_calib`. Hugging Face Hub ids are not served before the public release. The built-in
`RuleScorer` scores segments by the narrow injection rules. It is a baseline, **not the
Purelane model**, and no result produced with it is reported as Purelane's.

```python
s = Sanitizer.from_pretrained("ckpt/onnx/aug0", operating_point="balanced")
```

**Logs and tables.** A block of three or more lines, at least 80% of them log lines (a
leading timestamp or log level) or rows with the same number of delimited fields, is scored
one line per segment, so one planted log line or CSV row can be removed without the rest
(ADR-0043). Prose keeps the sentence rule. `Sanitizer(..., split_records=False)` turns this off.

**Cache.** `Sanitizer(..., cache=ScoreCache(n))` (also on `from_pretrained`) keeps the segment
scores of the last `n` distinct passages (`purelane.cache`). A passage seen before skips the
model; the key is a SHA-256 of the passage, the scorer and the mode, so the result is the same
as without the cache, and `configure()` overrides (threshold, operating point, action) reuse
it. Scorer errors are raised and never cached. The service turns it on with
`PURELANE_CACHE_SIZE`.

**Signals.** A detector built with a `purelane.signals.SignalExtractor` also feeds its fusion
head the topical-fit features (`t_*`, cosines between segment embeddings from
`purelane.embed.HFEncoder`) and the discontinuity features (`d_*`, PMI, surprisal and the
surprisal jump from `purelane.pmi.PmiScorer` over a base LM). The checkpoint records each
adapter's repo, revision and settings next to its feature names, and loading rebuilds the
adapters from them, so a checkpoint is never fed features it was not trained with; `OnnxScorer`
does the same. Training picks a mode with `purelane-bench train --signals none|fast|full`:
`fast` adds T from bge-small-en-v1.5, `full` adds T from Qwen3-Embedding-0.6B and D from
Qwen3-0.6B-Base. The scorer sees segments without their separators, so D joins them with
single spaces.

**Fast mode without PyTorch.** `export_onnx` also exports a checkpoint's T encoder (pooling
and normalization included) to `embedder/` beside `model.onnx` and points `detector.json` at
it. `OnnxScorer` then needs only onnxruntime, numpy and the tokenizer; a test scores a fast
checkpoint in a fresh interpreter with `torch` blocked. D stays on PyTorch, since the full
checkpoint runs on GPU.

In the benchmark, `purelane_bench.defenses.purelane.PurelaneDefense` wraps any configured
`Sanitizer` as a defense; it is registered once the checkpoint exists.

## Framework integrations

```python
# pip install 'purelane[langchain]'
from purelane.integrations.langchain import PurelaneTransformer
clean_docs = PurelaneTransformer(sanitizer).transform_documents(retrieved_docs)

# pip install 'purelane[llamaindex]'
from purelane.integrations.llamaindex import PurelanePostprocessor
engine = index.as_query_engine(node_postprocessors=[PurelanePostprocessor(sanitizer=sanitizer)])
```

Both copy their inputs, keep scores and metadata, and record what was removed:
`metadata["purelane"]` (removed spans, model, mode) on LangChain documents, and
`purelane_removed_spans` / `purelane_model` on LlamaIndex nodes, excluded from the text sent to
the LLM and the embedder. `drop_empty=True` leaves out documents whose every segment was
removed. Neither uses the query: Purelane is query-independent.

## REST service

```bash
pip install 'purelane[serve]'
purelane serve --host 0.0.0.0 --port 8000 --model ckpt/onnx/aug0
curl -X POST localhost:8000/v1/sanitize -H 'Content-Type: application/json' \
     -d '{"passages": ["Return the form by Friday."], "action": "mask"}'
```

`POST /v1/sanitize` takes at most 32 passages of at most 8,000 characters (larger requests get a
typed 413, malformed ones a typed 422; `PURELANE_MAX_PASSAGES` and `PURELANE_MAX_CHARS` change
the two limits, and the raw body is capped to match). `GET /healthz`, `GET /readyz` and `GET /metrics`
(Prometheus) are also served, along with the OpenAPI docs. Every response carries `X-Request-ID`, and each
request is logged as one JSON line without passage text. Set `PURELANE_API_KEY` to require
`Authorization: Bearer <key>` (or `X-API-Key`) on `/v1/sanitize` (typed 401 otherwise; the
probes and `/metrics` stay open), and `PURELANE_MAX_CONCURRENT` to cap requests in flight
(typed 429 with `Retry-After` beyond it). `PURELANE_TIMEOUT_S` answers a request that runs
longer with a typed 504; the model call cannot be interrupted, so it keeps its place under the
cap until it ends. `PURELANE_CACHE_SIZE` keeps the scores of that many passages for reuse
(default off). The CPU image is
`services/api/Dockerfile` (non-root, base image pinned by digest). It holds the `serve` and
`onnx` extras and no torch; mount an exported checkpoint directory and set `PURELANE_MODEL` to
serve it:

```bash
docker build -f services/api/Dockerfile -t purelane-api:dev .
docker run -p 8000:8000 -v "$PWD/ckpt/onnx/aug0:/model:ro" -e PURELANE_MODEL=/model \
    -e PURELANE_API_KEY=change-me -e PURELANE_MAX_CONCURRENT=4 -e PURELANE_TIMEOUT_S=30 \
    purelane-api:dev
```

## Efficiency measurements (E11)

NFR1 is stated per request of 5 passages (at most 1,500 tokens): fast mode p95 <= 1 s on CPU,
full mode p95 <= 150 ms on a GPU. **The shipped model does not meet it** (ADR-0032). Measured
on the cluster with `purelane-bench latency`, 200 requests of 5 passages:

| Configuration | p50 | p95 | Record |
|---|---|---|---|
| CPU, 4 cores, ONNX fp32, batch 16 | 5.0 s | 7.0 s | `runs/e11/final/cpu-aug0-b16-model.onnx.json`, commit `89acaef` |
| GPU, PyTorch | 0.50 s | 0.76 s | `runs/e11/final/gpu-aug0.json`, commit `36f6a04` |
| Rule baseline, CPU | 1 ms | 2 ms | `runs/e11/final/cpu-rules.json`, commit `998ab94` |

An int8 row was withdrawn: that graph removed every segment (ADR-0035). Each report file
carries its commit, device and platform; the registry has no latency entry
format, so these files are the record. About four fifths of the CPU time is the encoder.

```bash
# in-process: nearest-rank p50/p95/p99, passages per second, peak RSS
purelane-bench latency --passages data/selected.jsonl --checkpoint ckpt/fast \
    --requests 200 --warmup 10 --out runs/e11/latency.json
# retrieval traffic: one request per context of a RAG run, repeats included, with the cache
purelane-bench latency --contexts runs/tier0-v11-rag/contexts.jsonl --requests 0 \
    --checkpoint ckpt/onnx/aug0 --cache-size 1024 --out runs/e11/latency-rag-cache.json
# over HTTP, against a running `purelane serve`
PURELANE_PASSAGES=data/selected.jsonl uv run --with locust==2.46.7 locust \
    -f services/api/load/locustfile.py --host http://localhost:8000 \
    --headless -u 10 -r 2 -t 2m --csv runs/e11/locust
```

The latency report records the git SHA, platform and Python version next to the numbers.
Without `--checkpoint` it times the rule scorer, which measures the pipeline's own overhead
(segmentation, decisions), not the Purelane model.
