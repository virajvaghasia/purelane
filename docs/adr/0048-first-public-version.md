# ADR-0048: The first public release is 0.1.0

- **Status:** Accepted (2026-12-27)
- **Date:** 2026-12-27
- **Amends:** PLAN §12.5 versioning (`v0.1.0` at M1, `v0.5.0` at M2, `v1.0.0` at the public
  release) and ADR-0026 ("the `v0.1.0` tag stays")

## Context

The plan named three tags. Only `v0.1.0` was made, on 2026-10-14, in the private repository;
nothing was ever released under it. A 1.0 promises a stable library API and REST contract under
Semantic Versioning, and nobody outside the project has used either yet. The first version also
misses its latency target (ADR-0032), and the project calls itself pre-alpha.

## Decision

1. The first public release is `0.1.0`: `purelane`, `purelane-bench` and the web app share it.
2. The private tag `v0.1.0` is renamed `m1-2026-10-14` and points to the same commit. The new
   `v0.1.0` is made on launch day. No commit is rewritten: results-registry entries name commits
   by id.
3. `v0.5.0` is not tagged. `v1.0.0` waits until the library API and the REST contract have been
   used from outside and are declared stable.
4. The benchmark data keeps its own version (v1.1).

## Consequences

- A breaking change before 1.0 raises the minor version, as Semantic Versioning allows.
- The plan's release work package keeps its gate; only the number changes.
