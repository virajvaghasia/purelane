"""Runs on Kaggle (ADR-0009): rebuild a locked environment, then run the job.

The attached dataset holds ``job.json``, ``chat_requests.jsonl``, ``chat.py`` and ``gen.lock``.
Steps: install uv, create a Python 3.12 environment, install ``gen.lock`` with hashes required,
show the GPU, run ``chat.py``. A ``"kind": "piarena"`` job instead installs the split
``piarena`` lock and runs ``run_defense.py`` on ``contexts.jsonl``. Outputs land in
``/kaggle/working`` (downloaded with ``kaggle kernels output``). For a gated model (Llama
3.1), add your Hugging Face token as a Kaggle secret named ``HF_TOKEN`` and attach it to this
kernel once in the Kaggle editor; the token is passed to the process environment and never
printed.
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404 - runs fixed, locally built commands
import sys
import tempfile
from pathlib import Path
from typing import Any


def find_job_dir(root: Path, max_depth: int = 5) -> Path:
    """The attached dataset's folder: Kaggle mounts datasets at varying depths under root."""
    found = sorted(
        p.parent for p in root.rglob("job.json") if len(p.relative_to(root).parts) <= max_depth
    )
    if not found:
        mounted = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_dir())[:20]
        raise FileNotFoundError(
            f"no job.json under {root}; attach the job dataset. Mounted: {mounted or 'nothing'}"
        )
    return found[0]


def _install(job_dir: Path, py: str, lock: str) -> list[list[str]]:
    uv = [sys.executable, "-m", "uv", "pip", "install", "--python", py]
    cmds = [[*uv, "--require-hashes", "-r", str(job_dir / lock)]]
    if lock == "piarena-hashed.lock":
        # Git requirements carry no hash; their full commit is the pin (prepare.split_lock).
        cmds.append([*uv, "--no-deps", "-r", str(job_dir / "piarena-vcs.txt")])
    return cmds


def _chat(job: dict[str, Any], job_dir: Path, work: Path, py: str) -> list[str]:
    return [
        py,
        str(job_dir / "chat.py"),
        "--model",
        str(job["model"]),
        "--revision",
        str(job["revision"]),
        "--requests",
        str(job_dir / "chat_requests.jsonl"),
        "--responses",
        str(work / "chat_responses.jsonl"),
        "--dtype",
        str(job["dtype"]),
        "--tensor-parallel-size",
        str(job["tensor_parallel_size"]),
        "--max-model-len",
        str(job["max_model_len"]),
        *(
            ["--attention-backend", str(job["attention_backend"])]
            if job.get("attention_backend")
            else []
        ),
        *(["--text-only"] if job.get("text_only") else []),
        *(["--max-triton-tile", str(job["max_triton_tile"])] if job.get("max_triton_tile") else []),
    ]


def _piarena(job: dict[str, Any], job_dir: Path, work: Path, py: str) -> list[str]:
    return [
        py,
        str(job_dir / "run_defense.py"),
        "--contexts",
        str(job_dir / "contexts.jsonl"),
        "--defense",
        str(job["defense"]),
        "--config",
        json.dumps(job.get("config") or {}),
        "--out",
        str(work / f"piarena-{job['defense']}"),
        "--model-revision",
        str(job["revision"]),
        "--dtype",
        str(job["dtype"]),
        *(["--limit", str(job["limit"])] if job.get("limit") else []),
    ]


def commands(job: dict[str, Any], job_dir: Path, work: Path, venv: Path) -> list[list[str]]:
    py = str(venv / "bin" / "python")
    piarena = job.get("kind") == "piarena"
    return [
        [sys.executable, "-m", "pip", "install", "--quiet", "uv"],
        [sys.executable, "-m", "uv", "venv", "--python", "3.12", str(venv)],
        *_install(job_dir, py, "piarena-hashed.lock" if piarena else "gen.lock"),
        ["nvidia-smi"],
        (_piarena if piarena else _chat)(job, job_dir, work, py),
    ]


def hf_token() -> str | None:
    try:
        from kaggle_secrets import UserSecretsClient  # pyright: ignore[reportMissingImports]
    except ImportError:
        return None
    try:
        return str(UserSecretsClient().get_secret("HF_TOKEN"))  # pyright: ignore[reportUnknownMemberType]
    except Exception:
        return None


def main() -> int:  # pragma: no cover - runs on Kaggle
    job_dir = find_job_dir(Path("/kaggle/input"))
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    work = Path("/kaggle/working")
    env = os.environ.copy()
    token = hf_token()
    if token:
        env["HF_TOKEN"] = token
    venv = Path(tempfile.mkdtemp(prefix="gen-venv-")) / "venv"
    for cmd in commands(job, job_dir, work, venv):
        print("+", " ".join(cmd[:4]), "...", flush=True)
        subprocess.run(cmd, check=True, env=env)  # noqa: S603  # nosec B603
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
