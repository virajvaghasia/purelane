# Environment lockfiles

Each pipeline stage runs in one of three environments, and no stage imports code from another
(PLAN §5).

| Environment | Contents | Lockfile | How it is produced |
|---|---|---|---|
| `core` | `purelane` and `purelane-bench` runtime dependencies | `core.lock` | `just lock-core` (exported from `uv.lock`; CI fails if it is stale) |
| `gen` | vLLM 0.30.0 only | `gen.lock` | `uv pip compile gen.in --python-platform x86_64-unknown-linux-gnu --python-version 3.12 --generate-hashes -o gen.lock` |
| `piarena` | PIArena (commit `8bd7a89`) and the official baseline repos | `piarena.lock` | the same command on `piarena.in` |

`gen.in` and `piarena.in` list the inputs, pinned at Gate 0 and recorded in ADR-0003. Both locks
target Linux x86_64 with Python 3.12 and carry hashes, so `uv pip sync --require-hashes` installs
exactly these files. The exception is `piarena.lock`'s git requirement (PIArena itself): git
sources carry no hash, and uv refuses them in hash-required mode, so it is installed separately
with `--no-deps`, pinned by its full commit (`infra/kaggle/prepare.py` `split_lock` does the
split). Baselines that load pickle checkpoints or need remote code run
only in `piarena` (PLAN §7).
The spaCy model PromptLocate needs (`en_core_web_sm`) is not on PyPI, so `piarena.in` pins its
release wheel by URL and hash (ADR-0010).
