# Environment lockfiles

Each pipeline stage runs in one of three environments, and no stage imports code from another
(PLAN §5).

| Environment | Contents | Lockfile | How it is produced |
|---|---|---|---|
| `core` | `purelane` and `purelane-bench` runtime dependencies | `core.lock` | `just lock-core` (exported from `uv.lock`; CI fails if it is stale) |
| `gen` | vLLM only | `gen.lock` (Gate 0) | `uv pip compile gen.in --python-platform x86_64-unknown-linux-gnu --python-version 3.12 --generate-hashes -o gen.lock` |
| `piarena` | PIArena and the official baseline repos | `piarena.lock` (Gate 0) | the same command on `piarena.in` |

`gen.in` and `piarena.in` list the inputs; their versions and commits are pinned at Gate 0
(WP 03) and recorded in ADR-0003. Baselines that load pickle checkpoints or need remote code run
only in `piarena` (PLAN §7).
