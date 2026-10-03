# Security policy

## Supported versions

Purelane is pre-alpha. Only the latest commit on `main` receives fixes until `v1.0.0`.

## Reporting a vulnerability

Please report vulnerabilities privately; do not open a public issue or pull request.

- **While the repository is private** (until the public release), contact a maintainer directly
  through a private channel, for example a direct message to the platform and infrastructure
  owner listed in `docs/PLAN.md` §17.
- **After the public release**, use GitHub's *Report a vulnerability* button on the repository's
  Security tab (private vulnerability reporting).

Include what you found, how to reproduce it, and the impact you expect. We aim to acknowledge a
report within 3 working days and to agree a disclosure date with you; credit is given unless
you ask otherwise.

## Scope

In scope:

- the `purelane` library, CLI and REST service, including bypasses of its input limits
  (passages per request, characters per passage) and crashes on malformed input;
- the `purelane-bench` build and evaluation code, including injection into the judge or the
  data-construction model;
- supply-chain issues in this repository: dependencies, CI workflows, model loading.

Out of scope: an injected instruction that Purelane fails to remove is a detection error, not a
vulnerability. Report those as a regular issue with the passage, and use reserved domains
(`.example`, `.test`) and fictional `555-01xx` numbers in any payload you share.

## How the project protects itself

- Models are loaded from safetensors only, with `trust_remote_code=False`, and offline at
  inference.
- CI runs `pip-audit`, `bandit`, gitleaks and a license allowlist on every pull request, and
  needs no secrets. Third-party GitHub Actions are pinned by commit SHA.
- Dependabot proposes dependency and Action updates weekly.
