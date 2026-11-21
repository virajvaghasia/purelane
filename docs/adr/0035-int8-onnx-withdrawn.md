# ADR-0035: The int8 ONNX export is withdrawn; fp32 ONNX is the CPU format

- **Status:** Accepted (2026-11-21)
- **Date:** 2026-11-19
- **Amends:** ADR-0032 item 1 (the shipped model is served as safetensors and as fp32 ONNX)

## Context

PLAN §8 sets two parity targets for the exports, on real checkpoints: the fp32 ONNX graph
within 1e-3 of PyTorch, and the int8 graph at least 99.5% decision agreement. The integration
tests checked both on a tiny random model only; on the shipped checkpoint they were never
measured. `export-onnx` wrote `model.int8.onnx` (onnxruntime `quantize_dynamic`, QInt8) next to
every fp32 graph, and the E11 CPU latency rows and ADR-0032 quoted the int8 graph.

An unrelated red-team run that loaded the int8 graph removed every segment of every document,
with all scores between about 0.07 and 0.4. Measured on the cluster (CPU, AVX2, no VNNI;
`ckpt/aug/0`, export at commit `fd48043`, decisions at `balanced`, threshold 1.45e-3), on
12 red-team documents and 150 `val_tune` passages (2,429 segments, PyTorch removes 239):

| Graph | Decision agreement with PyTorch | Segments removed |
|---|---|---|
| fp32 `model.onnx` | 100.00% (largest score difference below 1e-4) | 239 |
| int8 as shipped (QInt8, per tensor) | 9.84% | 2,429 |
| int8, per channel | 9.92% | 2,427 |
| int8, MatMul only, per channel | 9.96% | 2,424 |
| int8, reduce range, per channel | 96.71% | 231 |
| uint8, MatMul only, reduce range, per channel | 96.58% | 212 |

A bisection over the encoder's 144 MatMul nodes (60 red-team and `val_tune` passages, 972
segments) puts the damage in the feed-forward layers: quantizing only those gives 11.3%
agreement, only the attention projections 99.7%, and layer 11 alone 28.5%. Single layers move
agreement between 89% and 99.7%, because the operating thresholds are small (about 1e-3) and a
small logit shift flips decisions next to them. DeBERTa's feed-forward activations have large
outliers that per-tensor dynamic quantization cannot represent; reduced range lessens the
overflow of 8-bit products on AVX2 CPUs but still misses the 99.5% target and removes fewer
attacks. Quantizing only attention keeps parity but quantizes almost no weights (the graph
shrinks by 4%), so it buys nothing.

Records: job outputs `runs/parity/{parity,int8,rr,bisect}-*.out` on the cluster (jobs 14370182,
14370279, 14371496, 14371497; commit `78fc699`). These are development checks, not registry
entries.

## Decision

1. **No int8 graph ships.** The CPU format is the fp32 ONNX graph, which matches PyTorch.
2. `export-onnx` writes fp32 only. `--parity-passages FILE` compares the export with the
   PyTorch checkpoint at `balanced` and writes `parity.json`; it fails if fp32 differs by more
   than 1e-3. `--int8` (which needs `--parity-passages`) also quantizes, and deletes the int8
   graph and fails if decision agreement is below 99.5%. The PLAN §8 targets are now checked on
   the real checkpoint at every export instead of on a tiny model only.
3. The E11 int8 rows are withdrawn: they timed a graph that removed everything. The fp32 rows
   stand. ADR-0032's int8 latencies for the smaller encoders are withdrawn with them; its
   decision does not change, because it rested on balanced BDRR, not on latency.
4. A later quantization attempt (static quantization with calibration data, keeping the
   feed-forward layers in fp32 or fp16, or a smaller encoder) needs its own ADR and must pass
   the same 99.5% gate.

## Consequences

- CPU latency of the shipped model is the fp32 figure (p95 7.0 s per 5-passage request on 4
  cores, batch 16), not 5.1 s. NFR1 was already recorded as not met (ADR-0032); the gap is
  wider.
- The fp32 graph is 737 MB instead of 243 MB.
- Every result reported for Purelane came from PyTorch checkpoints on the cluster, not from
  ONNX, so no test or validation number changes. The only consumers of the int8 graph were the
  E11 CPU rows and the invalid red-team run, which is not reported.
- Unit tests cover the comparison (`eval/parity.py`) and the option checks; the comparison on
  the real checkpoint runs on the cluster with the model extra.
