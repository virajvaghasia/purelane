# Engineering decisions

What was built to make Purelane safe to run as a service, what broke and how it was found, and
what was measured and left out. Each item points at the record behind it: an ADR, a commit, or
a job output. Numbers marked *dev* are development checks on validation data, not results-
registry entries.

## Exports are checked against the real model

The ONNX export used to write an int8 graph next to the fp32 one. Its parity tests ran on a
tiny random model only. On the shipped checkpoint the int8 graph agreed with PyTorch on 9.8% of
keep-or-remove decisions and removed every segment of every passage; fp32 agreed on 100%. A
bisection over the encoder's 144 MatMul nodes put the damage in the feed-forward layers, whose
activation outliers per-tensor dynamic quantization cannot represent. No quantization variant
reached the 99.5% agreement target (best 96.7%).

- The int8 graph was withdrawn and the latency rows that timed it with it
  ([ADR-0035](adr/0035-int8-onnx-withdrawn.md)).
- `export-onnx --parity-passages` now compares every export with the PyTorch checkpoint and
  fails above a 1e-3 score difference; `--int8` deletes the graph and fails below 99.5%
  agreement. The parity targets are checked on the real model at every export, not on a test
  model.

## CPU latency: 347 s to 7 s, still above target

The first CPU measurement of the exported model was 347 s p95 for a request of five passages
(4 cores; record `runs/e11/cpu-aug0-model.onnx.json`, 2026-11-04). Three causes, fixed in turn:

1. **The encoder ran once per explanation.** Each per-signal attribution reran the full DeBERTa
   graph. The export now writes the encoder and the small fusion head as separate graphs, so
   the encoder runs once and only the head reruns (commit `8cb0c30`).
2. **Thread oversubscription.** onnxruntime started one thread per core of the node, not per
   core the job was given; the session now uses the CPU affinity mask (same commit).
3. **Padding.** Windows are length-sorted into batches (`OnnxScorer(batch_size=n)`, commit
   `89acaef`).

Result: 5.0 s p50, 7.0 s p95 (record `runs/e11/final/cpu-aug0-b16-model.onnx.json`, commit
`89acaef`); GPU 0.76 s p95. Both miss the targets (1 s CPU, 150 ms GPU). About four fifths of
the remaining CPU time is the encoder itself. Smaller encoders were trained and measured
(deberta-v3-small and -xsmall): faster, but they remove more legitimate instructions, so the
v1 model stays and the miss is recorded ([ADR-0032](adr/0032-shipped-checkpoint-and-latency.md)).
The full table is in [Using the library](library.md).

## The service fails closed and refuses early

[Deploying the service](deployment.md) lists every setting. The design choices:

- **Nothing passes unsanitized.** Any error is a typed error response, never the original
  passage. Callers are told that dropping the passage is the safe reaction to 429, 500 or 504.
- **Cheap refusals first.** The API key is checked in a dependency that runs before the body is
  parsed (401, compared in constant time); the raw body size is checked by an ASGI middleware
  before parsing, including chunked bodies (413); a non-blocking semaphore caps work in flight
  (429 with `Retry-After`).
- **Timeouts are honest.** A model call cannot be interrupted, so after a 504 its worker keeps
  its slot under the concurrency cap until it ends; the cap counts real load.
- **Image.** Two-stage build without uv, pip or setuptools, no torch (834 MB); non-root
  (uid 10001), read-only root file system, no capabilities; base image pinned by digest.
  `just scan` (Grype) fails on fixable High or Critical findings: 13 before the rebuild,
  0 after. `just sbom` writes a CycloneDX SBOM.
- **No phoning home.** onnxruntime 1.29+ sends usage telemetry by default, including model file
  names and hashes. It is turned off in the image and by the library when it loads an ONNX
  checkpoint.

## A crash found by the test run

During the pre-registered test run, 3 of 2,930 instances failed: one attack was 595 characters
of Korean with no spaces, and the input splitter only cut on whitespace, so one word did not fit
the encoder window. The library raised an error rather than passing the text through (fail
closed), but any document could have crashed it. The frozen system was not changed during the
run; the 3 failures were reported (counted as attack successes in the worst case), and the fix
(cut oversize words by characters, with a regression test) was merged after the run ended
(commit `e62effa`). A property-based fuzz test (`just fuzz`) now runs 10,000 random inputs through the
sanitizer and 1,000 through the service.

Korean without spaces was later tested on purpose: the X1 translation stress set
([ADR-0037](adr/0037-x1-translation-and-no-space.md)) ran 92 Korean injections with every space
removed and 1,025 translated texts in six languages through the sanitizer with no error. It also
showed the limit that a crash hides: injections in non-Latin scripts are mostly not caught
(3-64%), which the model card now states.

## Every number is traceable

- Every cluster job records the full commit, marked dirty if tracked files changed; the
  results registry refuses dirty entries.
- Jobs refuse to start when `uv.lock` differs from the copy inside the container image.
- Reported tables are rendered from registry entries by `purelane-bench report`, never typed.
- `purelane-bench registry-verify --rescore` re-derives every registered number from the stored
  run files with the current code and fails on any difference. First full run (Dec 2, CARC job
  15307650, commit 39b07b8): all 882 records of the 45 entries reproduced exactly.
- About 1,150 unit tests at 99% coverage (90% line and branch required on core modules) plus
  integration tests on tiny models. Mutation testing: 83.7% of 7,580 mutants caught on the
  first full run (target 70%), then survivors in metrics, splits and scoring killed by new tests.

## Measured and not shipped

Features were built or tested, and left out because the measurement said so:

| Idea | What the measurement showed | Record |
|---|---|---|
| int8 export | 9.8% decision agreement | [ADR-0035](adr/0035-int8-onnx-withdrawn.md) |
| Smaller, faster encoders | More legitimate instructions removed | [ADR-0032](adr/0032-shipped-checkpoint-and-latency.md) |
| v2 detector trained on more human attacks | Catches far more human attacks, but flags 3-4x more benign prompts | [ADR-0033](adr/0033-v2-detector-human-attacks.md) |
| Reading joined words as words | Validation left no room for the required gain | [ADR-0036](adr/0036-joined-word-splitting.md) |
| A "review" band below the removal threshold | See below | this page |
| GPU speed-ups without a model change | See below | this page |
| A TF-IDF classifier instead of the transformer | See below | [ADR-0038](adr/0038-lexical-baseline.md) |

**A simpler model** (*dev*, 2026-11-29). A TF-IDF and logistic-regression classifier trained
on the same data, with the same reading of each sentence and thresholds fitted the same way
([ADR-0038](adr/0038-lexical-baseline.md)), catches as many template, obfuscated and
human-written attacks as the detector and removes as few benign directives. It falls behind
where context matters: author-voice attacks with no command words (65% vs 99% recall on
`recipe_dev`) and attacks split across sentences (76% vs 99%). Overall 78% vs 87%, past the
5-point line fixed before the run, so the transformer stays. Source: jobs 15105482-84 and the
saved evaluations of `ckpt/aug/0-2`.

**Review band** (*dev*, 2026-11-21). The idea: segments scoring between the strict and balanced
thresholds are kept but flagged for a person. On `val_tune` and `val_calib`, the three shipped
seeds catch every injected segment at balanced, so the band held only benign text (4-44
segments per seed). On `recipe_dev`, which holds the human-written attacks, most missed attacks
score near zero: the band reached 11, 3 and 4 of the 30, 48 and 45 misses while flagging 22, 0
and 68 benign segments. The scores carry no usable "unsure" signal, so a review queue would be
mostly benign text and still miss most attacks. Source: the per-segment scores that
`detector-eval` writes for `ckpt/aug/0`-`2`.

**GPU speed-ups** (*dev*, 2026-11-22, Tesla P100, `ckpt/aug/0`, the E11 request set of 200
requests of five passages). A stage profile put about two thirds of the request time in the
DeBERTa forward pass and about 30% in the embedding model of the T signal; token counting and
input building were small. Three changes were timed against the baseline (p95 720 ms):
counting tokens once per segment (693 ms, identical scores), fp16 autocast (697 ms, 0 decisions
changed), and one encoder pass over all passages of a request (798 ms, slower: padding to the
longest window outweighs the saved calls). None is worth its code; the remaining GPU time is
the models themselves, as on CPU. Source: a one-off profiling job (14450120) on the cluster.
