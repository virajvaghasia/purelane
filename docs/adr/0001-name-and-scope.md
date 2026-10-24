# ADR-0001: Name and scope

- **Status:** Accepted (the trademark search is an open item)
- **Date:** 2026-10-02

## Context

The project was proposed under another name that collides with published work, so it needs a
new name before any handle, package or paper uses it. The scope also has to be fixed early:
the benchmark, the metrics and the threat model all depend on what Purelane is and is not
trying to defend ([PLAN.md](../PLAN.md) §0, §0.2, §1, §3).

## Decision

**Name.** The system is **Purelane** and the benchmark is **Purelane-Bench** (PLAN §0.2).

| Thing | Name |
|---|---|
| GitHub org / repo | `purelane` / `purelane` (private until release) |
| Python packages | `purelane` and `purelane-bench`; import names `purelane`, `purelane_bench` |
| Hugging Face org | `purelane` (models, dataset, demo Space; nothing uploaded before release) |
| Slurm job prefix | `pl-<stage>` |

- All handles were free on Oct 1 (PyPI, npm, GitHub, Hugging Face), and no software trademark
  or company hits came up.
- The GitHub and Hugging Face orgs are created at the start because we use them immediately.
  PyPI gets no placeholder upload; availability is re-checked before release.

**Scope** (PLAN §1, §3).

- **Setting:** document QA / RAG. The system prompt and the user's question are trusted;
  retrieved passages are not.
- **Placement:** post-retrieval, pre-generation, segment-level and query-independent, so it can
  also run at ingestion.
- **Goal:** remove planted instructions while keeping the document's own legitimate
  directives, and measure that separately (BDRR).
- **Products:** a library, CLI, REST service and demo (`purelane`), plus the benchmark and
  evaluation harness (`purelane-bench`).
- **Out of scope:** multimodal input, tool-calling agents (stretch only), training-data
  poisoning, non-English text (stress only), knowledge corruption without an instruction
  (reference only).
- **Measured but not defended:** cross-passage split injections (X4) and white-box attacks on
  the detector.

## Consequences

- Every package, handle, doc and slide uses the Purelane names.
- Requests outside the scope above need a new ADR before work starts (PLAN §12.7, §19 scope
  creep rule).

## Open items

- **USPTO trademark search** (tmsearch.uspto.gov, classes 9 and 42) has not been run yet. Run it
  at Gate 0 and record the result here. If it finds a conflict, the pre-screened fallback name
  is `bonafy`, adopted through a new ADR.
