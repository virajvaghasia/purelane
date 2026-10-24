# ADR-0006: Release and licensing

- **Status:** Accepted (contributor and authorship clauses superseded by ADR-0026: single
  author)
- **Date:** 2026-10-02

## Context

The code, model, benchmark and paper should be releasable later, but nothing is published
before January 2027. Releasing later must not require renegotiating rights with any
contributor, and the data comes from sources with different licenses
([PLAN.md](../PLAN.md) §0, §18, §22).

## Decision

**Licensing.**

- Code is **Apache-2.0**, with a **DCO sign-off** (`git commit -s`) on every commit from the
  first one.
- Data is released **per subset under each source's own license** (CC BY-SA, CC BY-NC-SA,
  public domain, …), with a license field in every record. Where redistribution isn't allowed,
  only the build scripts are released.
- Test fixtures are synthetic or self-written; no copyrighted text is committed.
- Baseline code under non-commercial or copyleft licenses is never copied into our packages
  (PLAN §7).

**Timing.**

- **Nothing is published before January 2027:** no public repo, PyPI, Hugging Face model,
  dataset or Space, and no arXiv preprint. The repo stays private, and CI needs no secrets.
- **Release gate** (PLAN §18): git history is scrubbed (ADR-0026); the license audit passes; cards are complete; behavioral and regression
  suites pass; NFRs are measured and documented; security scans are clean; the docs build. If
  the gate fails, release the code and build scripts only and fix whatever blocked the rest.
- Release publishing uses OIDC trusted publishing, so no tokens are stored (PLAN §12.3).

**Identity and attribution** (PLAN §12.7, §22).

- Commits use the GitHub **noreply** email, so no personal address is exposed when
  the repo goes public.
- Commit messages, PR descriptions, tags and release notes carry **no AI-tool attribution**:
  no tool `Co-authored-by` trailers, no tool footers, no tool names. The human author's
  sign-off is the only attribution. A commit-message check enforces this locally and in CI.

**Credit and authorship** (PLAN §22).

- Single author (ADR-0026).

## Consequences

- Any contribution can be released without asking its author again, because the license and
  sign-off are in place from the first commit.
- A contribution without a sign-off cannot be merged.
- Some benchmark subsets may only be reproducible from build scripts, not downloadable.

## Open items

- The license table for the PLAN §4.1 data sources is started in Week 0 and completed by
  Gate 2.
- Before the repository goes public, history is scrubbed and checked per ADR-0026.
