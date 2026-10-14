# Infrastructure

Environments, Slurm templates and container definitions for CARC Discovery, the only compute
platform (PLAN §5, §12.5, §14; ADR-0014). The CARC guide is [`docs/carc.md`](../docs/carc.md).

| Path | What it holds | Status |
|---|---|---|
| `envs/` | One lockfile per isolated environment: `core`, `gen`, `piarena` | all three locked; `core.lock` is regenerated from `uv.lock` |
| `slurm/` | Job templates: GPU smoke test, generation, training sweep array | templates; stage commands land with the pipeline (WP 11) |
| `apptainer/` | Image definitions built from the lockfiles | base images pinned by digest |

No stage imports code from another environment, and nothing here holds a secret, an account
name or a personal path. Pass the Slurm account on the command line:

```bash
sbatch --account="$PL_ACCOUNT" infra/slurm/smoke.sbatch
```
