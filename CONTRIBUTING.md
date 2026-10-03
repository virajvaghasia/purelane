# Contributing to Purelane

The project plan, [`docs/PLAN.md`](docs/PLAN.md), is the source of truth. This page covers the
day-to-day mechanics; PLAN §12 has the full engineering standards.

## Setup

You need [uv](https://docs.astral.sh/uv/) and [just](https://just.systems/).

```bash
git clone <repo-url> purelane && cd purelane
just setup   # installs the locked environment and the pre-commit + commit-msg hooks
just test    # should be green on a fresh clone
```

`just` with no arguments lists every recipe. `just check` runs what CI runs.

## Commit identity and sign-off

Before your first commit, set your GitHub **noreply** email so no personal address ends up in
the history when the repository goes public:

```bash
git config user.name  "Your Name"
git config user.email "<id>+<username>@users.noreply.github.com"
```

Every commit needs a [DCO](https://developercertificate.org/) sign-off: `git commit -s`. By
signing off you certify that you wrote the change (or have the right to submit it) under the
project's Apache-2.0 license.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/), with a header of at most
72 characters:

```
feat(splits): keep near-duplicate clusters in one split

Why the change is needed, in a few lines.

Signed-off-by: Your Name <id+username@users.noreply.github.com>
```

Types: `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`, `revert`, `style`,
`test`. Add `!` after the type or scope for a breaking change.

**No tool attribution.** Commit messages, PR descriptions, tags and release notes never credit
an AI tool: no tool `Co-authored-by` trailers and no tool footers. Your sign-off is the only
attribution. (The project's own AI-use disclosure goes in the report's contribution statement,
PLAN §22.)

The `commit-msg` hook (`tools/check_commit_msg.py`) checks all of this locally, and CI checks
every commit, the PR title and the PR description again.

## Branches and pull requests

- Branch names: `feat/…`, `fix/…`, `exp/…`, `docs/…`.
- `main` is protected. PRs are squash-merged after green CI and one review (two for contract
  files: the schema, `DefenseOutput`, stage formats, split rules, metrics).
- Dependabot commits carry no sign-off, so CI skips the commit check on its PRs. Whoever
  squash-merges one adds their own `Signed-off-by` line to the squash commit.
- Keep PRs to about 400 changed lines. Link the work-package issue.
- Reviews happen within 24 hours.

## Definition of done (PLAN §15)

- Code and tests meet the PLAN §12.2 bars: ≥ 85% coverage overall, ≥ 90% line + branch on core
  modules, Hypothesis property tests where the plan lists them.
- `ruff`, strict `pyright`, `mkdocs build --strict`, `pip-audit`, `bandit`, gitleaks and the
  license allowlist all pass.
- Docs are updated. Data-producing work attaches sample output; experiments add a
  results-registry entry.

Code that produces a reported number is a tested CLI or script, never a notebook.

## Decisions and contracts

A change to a contract, model, metric or the scope needs an ADR in [`docs/adr/`](docs/adr/).
After a contract's freeze date (PLAN §18), changing it also needs two approvals including the
owner, and the ADR states what must be re-run.

## Data and safety rules

- Test fixtures are synthetic or self-written. Never commit copyrighted source text.
- Attack payloads use reserved domains (`.example`, `.test`) and fictional `555-01xx` phone
  numbers only.
- Models load from safetensors with `trust_remote_code=False`.
- Splits follow PLAN §4.8: a passage and all its variants stay in one split, the manifest is
  append-only, and the test split stays locked until pre-registration.

## Reporting security issues

See [SECURITY.md](SECURITY.md). Don't open a public issue for a vulnerability.
