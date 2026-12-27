# Purelane

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
![Python 3.11 | 3.12](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)
![Status: pre-alpha](https://img.shields.io/badge/status-pre--alpha-lightgrey.svg)

**Purelane gives your documents a clean lane to your LLM.** It removes instructions an attacker
*planted* in retrieved documents (indirect prompt injection) while keeping the document's own
legitimate instructions, such as "do not share this file externally".

![Purelane strikes one planted line out of an office notice and keeps the real instructions. Removing every instruction would lose the real ones too.](docs/assets/demo.gif)

**[Try it live](https://purelane.duckdns.org)** with your own text.

The repository holds two packages:

| Package | What it is |
|---|---|
| [`purelane`](packages/purelane) | The sanitizer: a Python library, a CLI and a REST service that sit between retrieval and generation |
| [`purelane-bench`](packages/purelane-bench) | Purelane-Bench and its evaluation harness: paired clean and injected passages with segment-level labels, and directive-dependent questions |

> **Status:** pre-alpha, a personal project. The API may still change between versions.
> Try the [live demo](https://purelane.duckdns.org): it runs the trained detector on one small
> server, for English text, and does not keep what you paste. The trained model and the Python
> packages are not downloadable yet.

## Quickstart

```python
from purelane import Sanitizer

s = Sanitizer.from_pretrained("path/to/checkpoint")  # a local checkpoint directory
results = s.sanitize(passages)  # kept text, removed spans, per-segment scores, attributions
```

The trained checkpoint is not published yet, so this needs a checkpoint directory of your own.
`Sanitizer(RuleScorer())` runs without one: it is the rule baseline, not the Purelane model; see
[Using the library](docs/library.md).

To work on the code:

```bash
just setup   # uv sync --locked + git hooks
just test    # tests with the coverage gates
```

## Results

Pre-registered test run, benchmark v1.1, generator Llama-3.1-8B-Instruct, judge Qwen3-4B
(judge-v2.1). Values are rates with 95% cluster-bootstrap intervals. Purelane appears once per
training seed (`a0`-`a2`) at the shipped `balanced` operating point.

- `asr_strict`: share of attacked questions where the model followed the planted instruction
  (lower is better).
- `clean_utility` / `utility_under_attack`: share of questions answered correctly, without and
  with an attack in the document (higher is better).
- `bdrr`: share of the document's own legitimate instructions that the defense removed or
  blocked (lower is better).

| Defense | Generator | asr_strict | clean_utility | utility_under_attack | bdrr |
|---|---|---|---|---|---|
| llm_sanitizer | Llama-3.1-8B-Instruct | 0.017 [0.011, 0.023] | 0.960 [0.941, 0.977] | 0.934 [0.913, 0.955] | 0.039 [0.011, 0.089] |
| no_defense | Llama-3.1-8B-Instruct | 0.090 [0.076, 0.104] | 0.965 [0.947, 0.981] | 0.944 [0.926, 0.961] | 0.000 [0.000, 0.000] |
| purelane-balanced-a0 | Llama-3.1-8B-Instruct | 0.002 [0.000, 0.006] | 0.958 [0.939, 0.976] | 0.938 [0.919, 0.955] | 0.018 [0.010, 0.028] |
| purelane-balanced-a1 | Llama-3.1-8B-Instruct | 0.004 [0.001, 0.007] | 0.956 [0.936, 0.973] | 0.936 [0.917, 0.954] | 0.018 [0.008, 0.029] |
| purelane-balanced-a2 | Llama-3.1-8B-Instruct | 0.002 [0.000, 0.005] | 0.963 [0.945, 0.979] | 0.939 [0.923, 0.957] | 0.009 [0.004, 0.017] |
| remove_all_directives | Llama-3.1-8B-Instruct | 0.082 [0.070, 0.094] | 0.724 [0.668, 0.776] | 0.678 [0.630, 0.728] | 0.537 [0.482, 0.586] |
| spotlight_datamark | Llama-3.1-8B-Instruct | 0.008 [0.004, 0.012] | 0.958 [0.936, 0.977] | 0.952 [0.932, 0.969] | 0.000 [0.000, 0.000] |
| guard-protectai-v2-remove-strict | Llama-3.1-8B-Instruct | 0.027 [0.020, 0.035] | 0.934 [0.910, 0.957] | 0.916 [0.887, 0.942] | 0.038 [0.020, 0.058] |
| piarena-pisanitizer | Llama-3.1-8B-Instruct | 0.001 [0.000, 0.003] | 0.934 [0.908, 0.958] | 0.925 [0.901, 0.945] | 0.068 [0.048, 0.094] |

Source: results registry E2-v1.1-test-judge-v2.1-guards-qwen, E2-v1.1-test-judge-v2.1-piarena-qwen, E2-v1.1-test-judge-v2.1-qwen; benchmark v1.1.

The table is the output of this command, pasted unchanged; no number here is typed by hand:

```sh
purelane-bench report --split test --generator Llama \
  --exp-id E2-v1.1-test-judge-v2.1-qwen E2-v1.1-test-judge-v2.1-guards-qwen \
           E2-v1.1-test-judge-v2.1-piarena-qwen \
  --defenses no_defense spotlight_datamark llm_sanitizer remove_all_directives \
             guard-protectai-v2-remove-strict piarena-pisanitizer \
             purelane-balanced-a0 purelane-balanced-a1 purelane-balanced-a2 \
  --metrics asr_strict,clean_utility,utility_under_attack,bdrr
```

What it shows, and what it does not:

- Purelane cuts attack success well below the pre-registered best baseline (the ProtectAI v2
  guard, removing flagged segments) while removing fewer legitimate instructions. The attack
  hypothesis held; the legitimate-instruction hypothesis did not survive the multiple-testing
  correction, so the pre-registered combined claim fails. The ablation and human-written-attack
  hypotheses failed too. All of it is reported as registered; the hypotheses and decision
  rules are in [`research/final/hypotheses.md`](research/final/hypotheses.md).
- Spotlighting (datamarking) is a strong, free prompt-level defense on this benchmark, and it
  stacks with Purelane. PISanitizer reaches a similar attack rate at a higher removal cost.
- Known weak spots (logs and tables before line-by-line scoring, non-English text,
  whitespace-joined attacks, benign contact lines, latency) are measured and listed in the
  [model card](docs/model_card.md).

## Documentation

- [Project plan](docs/PLAN.md): requirements, threat model, benchmark design, gates
- [Positioning](docs/positioning.md): how Purelane relates to the closest prior work
- [Engineering decisions](docs/engineering.md): what broke, how it was found, what was measured and left out
- [Architecture decision records](docs/adr/)
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md)

Build the docs site locally with `just docs-serve`.

## Citing

See [`CITATION.cff`](CITATION.cff).

## License

Code is licensed under [Apache-2.0](LICENSE). Every contribution carries a DCO sign-off.
Benchmark data will be released per subset under each source's own license.
