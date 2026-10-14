# ADR-0022: Checks run on CARC and locally; the Kaggle path is removed

- **Status:** Accepted (2026-10-13)
- **Date:** 2026-10-13

## Context

**GitHub Actions.** The engineering bars (PLAN §12) were enforced by the CI workflow. While the
repository is private, Actions draws on a monthly allowance of free minutes, and by Oct 12 about
90% of it was used. The workflow was disabled that day. The bars themselves did not change.

**Kaggle.** ADR-0009 made Kaggle the GPU fallback while CARC had no compute account. ADR-0014
made CARC the only platform and kept `infra/kaggle/` "for the record". No reported run uses it,
and its tests and one model pin (a 4-bit Gemma build for Kaggle's T4s) still had to be
maintained.

## Decision

1. **Tests and coverage** run as a Slurm job on a CARC CPU node:
   `infra/slurm/tests.sbatch`. It uses the core image with the checkout's packages and the
   test packages pinned in `uv.lock`, and applies the same coverage gates (85% overall, 90% on
   the core modules). Integration tests with tiny models run on CARC too, on request.
2. **Pre-commit hooks** stay the gate on every commit: ruff, pyright, formatting, gitleaks,
   the invisible-character check and the commit-message check.
3. **Security and license scans** (pip-audit, bandit, the license allowlist) run before each
   tag (`v0.1.0`, `v0.5.0`), with their output kept next to the tag's release notes.
4. **The workflow is re-enabled** when the monthly allowance allows, at the latest for the
   Gate 4 check and each tag, and permanently once the repository is public (public
   repositories have no minute limit).
5. **`infra/kaggle/`, its tests and the Kaggle-only model pin are removed.** Git history keeps
   them, which is the record ADR-0014 asked for. This supersedes that item of ADR-0014.

## Consequences

- Gate 4 ("coverage, type and security gates green") is met by the CARC job and the tag-time
  scans; their logs are the evidence.
- Nothing in the repository runs on Kaggle; old Kaggle outputs were never part of a reported
  number (ADR-0014).
