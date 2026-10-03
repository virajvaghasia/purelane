# Purelane

[![CI](https://github.com/purelane/purelane/actions/workflows/ci.yml/badge.svg)](https://github.com/purelane/purelane/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
![Python 3.11 | 3.12](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)
![Status: pre-alpha](https://img.shields.io/badge/status-pre--alpha-lightgrey.svg)

**Purelane gives your documents a clean lane to your LLM.** It removes instructions an attacker
*planted* in retrieved documents (indirect prompt injection) while keeping the document's own
legitimate instructions, such as "do not share this file externally".

The repository holds two packages:

| Package | What it is |
|---|---|
| [`purelane`](packages/purelane) | The sanitizer: a Python library, a CLI and a REST service that sit between retrieval and generation |
| [`purelane-bench`](packages/purelane-bench) | Purelane-Bench and its evaluation harness: paired clean and injected passages with segment-level labels, and directive-dependent questions |

> **Status:** pre-alpha, under active development as a personal project.
> The repository is private until the public release (January 2027 or later). Nothing below
> is a released API yet.

## Quickstart

The library API is planned for `v0.5.0` (PLAN §11). Until then this is the shape it will take:

```python
from purelane import Sanitizer

s = Sanitizer.from_pretrained(
    "purelane/purelane-deberta-v3-base", mode="full", operating_point="balanced"
)
results = s.sanitize(passages)  # kept text, removed spans, per-segment scores, attributions
```

To work on the code:

```bash
just setup   # uv sync --locked + git hooks
just test    # tests with the coverage gates
```

## Results

No results yet. Every number in this table will come from a results-registry entry (config,
git SHA, benchmark version, model revisions); nothing here is typed by hand.

## Documentation

- [Project plan](docs/PLAN.md): requirements, threat model, benchmark design, gates
- [Positioning](docs/positioning.md): how Purelane relates to the closest prior work
- [Architecture decision records](docs/adr/)
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md)

Build the docs site locally with `just docs-serve`.

## Citing

See [`CITATION.cff`](CITATION.cff).

## License

Code is licensed under [Apache-2.0](LICENSE). Every contribution carries a DCO sign-off.
Benchmark data will be released per subset under each source's own license.
