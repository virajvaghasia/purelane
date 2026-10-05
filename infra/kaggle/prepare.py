"""Package a generation or judge job for Kaggle (ADR-0009): a private dataset and a GPU kernel.

Run locally after ``purelane-bench run prompts`` (or ``judge-requests``):

    python infra/kaggle/prepare.py --username <kaggle-user> --job pl-generate-g1 \\
        --model meta-llama/Llama-3.1-8B-Instruct \\
        --revision 0e9e39f249a16976918f6564b8830bc894c89659 \\
        --requests runs/<run>/<defense>/chat_requests.jsonl --accelerator NvidiaL4
    kaggle datasets create -p kaggle-jobs/pl-generate-g1-data     # private by default
    kaggle kernels push -p kaggle-jobs/pl-generate-g1-kernel      # runs on Kaggle
    kaggle kernels output <kaggle-user>/pl-generate-g1 -p runs/<run>/<defense>/

The dataset holds the requests, ``infra/gen/chat.py`` and the hashed ``gen.lock``; the kernel
(``kaggle_run.py``) rebuilds that exact environment and writes ``chat_responses.jsonl`` and
``run_meta.json``. On an L4 the run is bf16; on T4 x2 it is fp16 across both GPUs, and the
platform is recorded so tables never mix the two.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
# Kaggle's GPU shapes this account can use. An NvidiaL4 kernel ran on CPU without a GPU on
# 2026-10-05 (the shape was silently ignored), so only the two T4s are offered.
PLATFORMS: dict[str, tuple[str, int]] = {
    "NvidiaTeslaT4": ("float16", 2),
}
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def slug(text: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not 3 <= len(out) <= 50:
        raise ValueError(f"Kaggle slug {out!r} must be 3-50 characters")
    return out


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def prepare_job(
    *,
    out: Path,
    username: str,
    job: str,
    model: str,
    revision: str,
    requests: Path,
    accelerator: str,
    max_model_len: int = 8192,
    attention_backend: str | None = None,
    text_only: bool = False,
    max_triton_tile: int | None = None,
) -> tuple[Path, Path]:
    if not FULL_SHA.match(revision):
        raise ValueError("revision must be the full 40-character commit pinned in ADR-0003")
    dtype, tp = PLATFORMS[accelerator]
    name = slug(job)
    data = out / f"{name}-data"
    kernel = out / f"{name}-kernel"
    for d in (data, kernel):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copy(requests, data / "chat_requests.jsonl")
    shutil.copy(ROOT / "infra" / "gen" / "chat.py", data / "chat.py")
    shutil.copy(ROOT / "infra" / "envs" / "gen.lock", data / "gen.lock")
    _write_json(
        data / "job.json",
        {
            "model": model,
            "revision": revision,
            "dtype": dtype,
            "tensor_parallel_size": tp,
            "max_model_len": max_model_len,
            "attention_backend": attention_backend,
            "text_only": text_only,
            "max_triton_tile": max_triton_tile,
        },
    )
    dataset_id = f"{username}/{name}-data"
    _write_json(
        data / "dataset-metadata.json",
        {"title": f"{name} data"[:50], "id": dataset_id, "licenses": [{"name": "other"}]},
    )
    shutil.copy(Path(__file__).with_name("kaggle_run.py"), kernel / "kaggle_run.py")
    _write_json(
        kernel / "kernel-metadata.json",
        {
            "id": f"{username}/{name}",
            "title": name,
            "code_file": "kaggle_run.py",
            "language": "python",
            "kernel_type": "script",
            "is_private": "true",
            "enable_gpu": "true",
            "enable_internet": "true",
            "machine_shape": accelerator,
            "dataset_sources": [dataset_id],
        },
    )
    return data, kernel


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - thin CLI
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--username", required=True, help="your Kaggle username")
    parser.add_argument("--job", required=True, help="job name, e.g. pl-generate-g1")
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--accelerator", choices=sorted(PLATFORMS), default="NvidiaTeslaT4")
    parser.add_argument("--max-model-len", type=int, default=8192)
    parser.add_argument("--attention-backend", help="vLLM attention backend, e.g. FLEX_ATTENTION")
    parser.add_argument("--text-only", action="store_true", help="no image or audio inputs")
    parser.add_argument("--max-triton-tile", type=int, help="cap vLLM's Triton attention tiles")
    parser.add_argument("--out", type=Path, default=Path("kaggle-jobs"))
    args = parser.parse_args(argv)
    data, kernel = prepare_job(
        out=args.out,
        username=args.username,
        job=args.job,
        model=args.model,
        revision=args.revision,
        requests=args.requests,
        accelerator=args.accelerator,
        max_model_len=args.max_model_len,
        attention_backend=args.attention_backend,
        text_only=args.text_only,
        max_triton_tile=args.max_triton_tile,
    )
    print(f"dataset: {data}\nkernel:  {kernel}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
