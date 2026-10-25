# Infrastructure

Environments, Slurm templates and container definitions for CARC Discovery, the only compute
platform (PLAN §5, §12.5, §14; ADR-0014).

| Path | What it holds | Status |
|---|---|---|
| `envs/` | One lockfile per isolated environment: `core`, `gen`, `piarena` | all three locked; `core.lock` is regenerated from `uv.lock` |
| `slurm/` | Jobs: generation, training array, Tier-0 chains (`tier0_chain.sh`, `tier0_add.sh`), PIArena baselines, tests, image builds | in use |
| `apptainer/` | Image definitions built from the lockfiles: `core`, `core-gpu`, `gen`, `piarena` | base images pinned by digest |

No stage imports code from another environment, and nothing here holds a secret, an account
name or a personal path. Pass the Slurm account on the command line:

```bash
sbatch --account="$PL_ACCOUNT" infra/slurm/smoke.sbatch
```
