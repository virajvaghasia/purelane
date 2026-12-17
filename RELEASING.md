# Releasing Purelane

This is the release process for maintainers. Day-to-day contribution mechanics are in
[`CONTRIBUTING.md`](CONTRIBUTING.md); the project plan is [`docs/PLAN.md`](docs/PLAN.md).

## Versioning

Purelane follows [Semantic Versioning](https://semver.org/). Both packages (`purelane`,
`purelane-bench`) share one version.

- **MAJOR** — a breaking change to the library API, the REST contract, or the benchmark schema.
- **MINOR** — new features, backward compatible.
- **PATCH** — bug fixes only.

A breaking change is also marked in its commit (`feat!:` / `fix!:` or a `BREAKING CHANGE:`
footer). The benchmark data version is tracked separately from the package version.

## Changelog

[`CHANGELOG.md`](CHANGELOG.md) follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/):
work accrues under `## [Unreleased]`; at release it moves to `## [X.Y.Z] - YYYY-MM-DD` and an
empty `[Unreleased]` is left on top. Entries are the human-written summary; the Conventional
Commit history is the machine-readable record.

> **Planned:** once CI is enabled (at the public release), release automation moves to
> [release-please](https://github.com/googleapis/release-please), which opens a release PR that
> bumps the version and sections the changelog from the Conventional Commit history. Until then
> the changelog and version bump are done by hand in the release commit.

## Release checklist

1. **Green on the release tip.** The full suite passes (`infra/slurm/tests.sbatch` unit +
   integration on CARC while CI is off; CI once enabled), `ruff`, strict `pyright`,
   `mkdocs build --strict`, `pip-audit`, `bandit`, and the license allowlist are clean.
2. **Numbers trace to the registry.** Every number in the README, docs and any paper is
   rendered from the results registry via `purelane-bench report` — never hand-typed
   ([`CONTRIBUTING.md`](CONTRIBUTING.md) definition of done).
3. **Pick the version** and update `packages/purelane/pyproject.toml` and
   `packages/purelane-bench/pyproject.toml`.
4. **Section the changelog** (`[Unreleased]` → `[X.Y.Z] - <date>`).
5. **Release commit:** `chore(release): X.Y.Z`, DCO-signed (`git commit -s`), no tool
   attribution (Conventional Commits; the `commit-msg` hook enforces this).
6. **Tag it, signed:** `git tag -s vX.Y.Z -m "Purelane X.Y.Z"` and push the tag.
7. **GitHub release:** `gh release create vX.Y.Z` with the changelog slice as notes.
8. **Packages (if publishing to PyPI):** build and `twine check`, verify on TestPyPI in a clean
   venv, then upload. A PyPI version can never be reused, so confirm the number first.

## Demo check

Before anything goes public, the demo runs privately on its host (ADR-0046, `docs/deployment.md`
"Private VM") and must pass the smoke test against a reference copy of the same checkpoint:

1. Upload the fp32 ONNX export (with its `parity.json`) to the **private** model repo and pin
   its full commit in `infra/vm/model.env`.
2. Run a reference copy where the checkpoint was made (CARC) and record its decisions:
   `python3 -I tools/space/smoke.py <url> --record reference.json`.
3. Deploy with `tools/vm/deploy.sh <ip> <release commit>`.
4. Through an SSH tunnel to the app's port, `python3 -I tools/space/smoke.py
   http://127.0.0.1:7860 --frame-ancestors "'none'" --expect reference.json --burst 6` passes;
   open every screen by hand once.

## Public-release gate

The first public release has extra, one-time steps the owner runs before flipping the repo
public (privacy/name clearance; see ADR-0026 and ADR-0001). Those are tracked in the owner's
private runbook and each is confirmed before it runs. Nothing is published to a public repo,
PyPI, Hugging Face or arXiv before that gate.
