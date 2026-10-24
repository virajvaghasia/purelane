# ADR-0006: Release and licensing

- **Status:** Accepted (project and contributor clauses superseded by ADR-0026: single author,
  not a project)
- **Date:** 2026-10-02

## Context

The team wants the code, model, benchmark and paper to be releasable after release, but
nothing may be published during the pre-release period. Releasing later must not require renegotiating
rights with every contributor, and the data comes from sources with different licenses
([PLAN.md](../PLAN.md) §0, §18, §22).

## Decision

**Licensing.**

- Code is **Apache-2.0**, with a **DCO sign-off** (`git commit -s`) on every commit from the
  first one, as agreed at kickoff.
- Data is released **per subset under each source's own license** (CC BY-SA, CC BY-NC-SA,
  public domain, …), with a license field in every record. Where redistribution isn't allowed,
  only the build scripts are released.
- Test fixtures are synthetic or self-written; no copyrighted text is committed.
- Baseline code under non-commercial or copyleft licenses is never copied into our packages
  (PLAN §7).

**Timing.**

- **Nothing is published before January 2027:** no public repo, PyPI, Hugging Face model,
  dataset or Space, and no arXiv preprint. The repo stays private, and CI needs no secrets.
- **Release gate** (PLAN §18): the pre-release period has ended; policy is confirmed with the
  project owner; all members are notified at least 2 weeks ahead with credit and authorship
  handled as below; the license audit passes; cards are complete; behavioral and regression
  suites pass; NFRs are measured and documented; security scans are clean; the docs build. If
  the gate fails, release the code and build scripts only and fix whatever blocked the rest.
- Release publishing uses OIDC trusted publishing, so no tokens are stored (PLAN §12.3).

**Identity and attribution** (PLAN §12.7, §22).

- Everyone commits with their GitHub **noreply** email, so no personal address is exposed when
  the repo goes public.
- Commit messages, PR descriptions, tags and release notes carry **no AI-tool attribution**:
  no tool `Co-authored-by` trailers, no tool footers, no tool names. The human author's
  sign-off is the only attribution. A commit-message check enforces this locally and in CI.
- AI assistance is disclosed as the project requires, in the contribution statement.

**Credit and authorship** (PLAN §22).

- All contributors are credited in the repo.
- Every contributor is offered paper authorship; anyone who opts out is acknowledged instead.

## Consequences

- Any contribution can be released without asking its author again, because the license and
  sign-off are in place from the first commit.
- A contribution without a sign-off cannot be merged.
- Some benchmark subsets may only be reproducible from build scripts, not downloadable.

## Open items

- policy on publishing has not been confirmed with the project owner yet; confirm it
  before the release gate.
- The license table for the PLAN §4.1 data sources is started in Week 0 and completed by
  Gate 2.
- Paper author order is decided before submission and recorded here.
- Before the repository goes public, the release lead checks that no team member's name
  appears outside `CITATION.cff` and the release notes (team roles are written as roles,
  in history as well; history was rewritten once on Oct 13, before anyone else had a
  copy), and that project-only material stays out of the published docs site.
