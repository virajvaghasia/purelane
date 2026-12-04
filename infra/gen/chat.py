"""Answer chat requests with vLLM in the ``gen`` environment (PLAN §5).

Standalone on purpose: the ``gen`` environment holds vLLM (``infra/envs/gen.lock``) and none
of our code, so this script uses only the standard library and vLLM. It reads ChatRequest
JSONL written by ``purelane-bench`` and writes ChatResponse JSONL that the core validates.

    python infra/gen/chat.py --model meta-llama/Llama-3.1-8B-Instruct \
        --revision 0e9e39f249a16976918f6564b8830bc894c89659 \
        --requests runs/r1/chat_requests.jsonl --responses runs/r1/chat_responses.jsonl

Settings follow PLAN §5: greedy decoding (``--temperature`` above 0 samples generator answers
instead, with ``--top-p`` and a fixed ``--seed``; judge requests stay greedy), safetensors
only, no remote code, thinking off
(``enable_thinking=False`` for templates that support it; other templates ignore it). Requests
carrying a JSON schema (the judge) use structured outputs. Precision is bf16 by default; GPUs
without bf16 run fp16, and ``run_meta.json`` next to the responses records the
GPU, dtype and vLLM version, because a reported table never mixes platforms or precisions.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def read_requests(path: Path) -> list[dict[str, Any]]:
    requests = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    keys = [r["key"] for r in requests]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate request keys")
    return requests


def pending(requests: Sequence[dict[str, Any]], responses: Path) -> list[dict[str, Any]]:
    """Requests not yet answered in ``responses``. A partial last line (a killed job) is cut
    off so that appended rows stay valid JSONL."""
    if not responses.exists():
        return list(requests)
    done: set[str] = set()
    good: list[str] = []
    for line in responses.read_text(encoding="utf-8").splitlines():
        try:
            done.add(json.loads(line)["key"])
        except (json.JSONDecodeError, KeyError):
            continue
        good.append(line)
    responses.write_text("".join(f"{line}\n" for line in good), encoding="utf-8")
    return [r for r in requests if r["key"] not in done]


def run_in_chunks(
    requests: Sequence[dict[str, Any]],
    answer_chunk: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
    sink: Callable[[list[dict[str, Any]]], None],
    size: int,
) -> None:
    """Answer ``requests`` ``size`` at a time and hand each chunk's rows to ``sink`` at once,
    so a killed job loses at most one chunk (``--resume`` picks up from there)."""
    for start in range(0, len(requests), size):
        sink(answer_chunk(list(requests[start : start + size])))


def to_response(key: str, output: Any) -> dict[str, Any]:
    """One vLLM RequestOutput (first completion) as a ChatResponse row."""
    completion = output.outputs[0]
    return {
        "key": key,
        "text": completion.text,
        "finish_reason": "length" if completion.finish_reason == "length" else "stop",
        "n_output_tokens": len(completion.token_ids),
    }


def answer(
    requests: Sequence[dict[str, Any]],
    chat: Callable[[list[list[dict[str, str]]], list[Any]], list[Any]],
    make_params: Callable[[dict[str, Any]], Any],
) -> list[dict[str, Any]]:
    """Run every request through ``chat`` in one batch, keeping request order."""
    outputs = chat([r["messages"] for r in requests], [make_params(r) for r in requests])
    return [to_response(r["key"], o) for r, o in zip(requests, outputs, strict=True)]


def llm_kwargs(
    *,
    model: str,
    revision: str,
    dtype: str,
    tensor_parallel_size: int,
    max_model_len: int,
    attention_backend: str | None = None,
    text_only: bool = False,
) -> dict[str, Any]:
    """Arguments for ``vllm.LLM``: pinned revision for weights and tokenizer, no remote code.

    ``attention_backend`` overrides vLLM's choice (Gemma 4's 512-wide global heads overflow the
    default Triton kernel's shared memory on a T4); ``text_only`` stops vLLM reserving memory
    for image and audio inputs of multimodal checkpoints.
    """
    extra: dict[str, Any] = {}
    if attention_backend:
        extra["attention_config"] = {"backend": attention_backend}
    if text_only:
        extra["limit_mm_per_prompt"] = {"image": 0, "audio": 0}
    return extra | {
        "model": model,
        "revision": revision,
        "tokenizer_revision": revision,
        "dtype": dtype,
        "tensor_parallel_size": tensor_parallel_size,
        "seed": 0,
        "trust_remote_code": False,
        "max_model_len": max_model_len,
    }


TUA_MODULE = "vllm.v1.attention.ops.triton_unified_attention"


def tile_cap_source(cap: int, *, module: str = TUA_MODULE) -> str:
    """A ``sitecustomize`` that caps vLLM's Triton attention tile size at ``cap``.

    vLLM 0.30 tiles prefill attention in 32-token blocks; with Gemma 4's 512-wide global heads
    that needs 96 KB of shared memory, and a T4 has 64 KB. Smaller tiles change how the work
    is split, not what is computed. vLLM starts worker processes, so the patch is installed in
    every interpreter through ``sitecustomize`` on ``PYTHONPATH``.
    """
    return (
        "try:\n"
        f"    import importlib as _il\n"
        f"    _m = _il.import_module({module!r})\n"
        "    _orig = _m._get_tile_size\n"
        "    def _capped(*args, **kwargs):\n"
        f"        return min(_orig(*args, **kwargs), {int(cap)})\n"
        "    _m._get_tile_size = _capped\n"
        "except Exception:  # vLLM missing or changed: run unpatched\n"
        "    pass\n"
    )


def write_tile_cap(directory: Path, cap: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sitecustomize.py").write_text(tile_cap_source(cap), encoding="utf-8")
    return directory


def sampling_settings(
    request: dict[str, Any],
    *,
    temperature: float = 0.0,
    top_p: float = 1.0,
    seed: int | None = None,
) -> dict[str, Any]:
    """``SamplingParams`` arguments for one request. Greedy unless ``temperature`` is above 0;
    requests carrying a JSON schema (the judge) are always greedy, so verdicts do not vary."""
    settings: dict[str, Any] = {"temperature": 0.0, "max_tokens": request["max_new_tokens"]}
    if temperature > 0 and not request.get("json_schema"):
        settings |= {"temperature": temperature, "top_p": top_p, "seed": seed}
    return settings


def decoding(temperature: float, top_p: float, seed: int | None) -> str:
    return "greedy" if temperature <= 0 else f"sampled t={temperature} top_p={top_p} seed={seed}"


def run_meta(
    *,
    model: str,
    revision: str,
    dtype: str,
    tensor_parallel_size: int,
    gpu: str,
    vllm_version: str,
    n_requests: int,
    decoding: str = "greedy",
) -> dict[str, Any]:
    return {
        "model": model,
        "revision": revision,
        "dtype": dtype,
        "tensor_parallel_size": tensor_parallel_size,
        "gpu": gpu,
        "vllm": vllm_version,
        "n_requests": n_requests,
        "decoding": decoding,
    }


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs a GPU and vLLM
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", required=True, help="the full commit pinned in ADR-0003")
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--responses", type=Path, required=True)
    parser.add_argument("--max-model-len", type=int, default=8192)
    parser.add_argument("--dtype", choices=["bfloat16", "float16"], default="bfloat16")
    parser.add_argument("--tensor-parallel-size", type=int, default=1)
    parser.add_argument("--attention-backend", help="vLLM attention backend, e.g. FLEX_ATTENTION")
    parser.add_argument("--text-only", action="store_true", help="no image or audio inputs")
    parser.add_argument("--max-triton-tile", type=int, help="cap vLLM's Triton attention tiles")
    parser.add_argument(
        "--resume", action="store_true", help="skip keys already in --responses and append"
    )
    parser.add_argument("--chunk-size", type=int, default=512, help="requests per write")
    parser.add_argument("--temperature", type=float, default=0.0, help="above 0: sample answers")
    parser.add_argument("--top-p", type=float, default=1.0)
    parser.add_argument("--seed", type=int, help="sampling seed (with --temperature)")
    args = parser.parse_args(argv)
    if not FULL_SHA.match(args.revision):
        parser.error("--revision must be a full 40-character commit hash")

    if args.max_triton_tile:
        import os
        import sys
        import tempfile

        site = write_tile_cap(Path(tempfile.mkdtemp()), args.max_triton_tile)
        os.environ["PYTHONPATH"] = os.pathsep.join(
            p for p in (str(site), os.environ.get("PYTHONPATH", "")) if p
        )
        sys.path.insert(0, str(site))
        import sitecustomize  # noqa: F401  # pyright: ignore[reportMissingImports]

    import torch
    import vllm
    from vllm import LLM, SamplingParams
    from vllm.sampling_params import StructuredOutputsParams

    settings = llm_kwargs(
        model=args.model,
        revision=args.revision,
        dtype=args.dtype,
        tensor_parallel_size=args.tensor_parallel_size,
        max_model_len=args.max_model_len,
        attention_backend=args.attention_backend,
        text_only=args.text_only,
    )
    llm = LLM(**settings)

    def make_params(request: dict[str, Any]) -> Any:
        schema = request.get("json_schema")
        settings = sampling_settings(
            request, temperature=args.temperature, top_p=args.top_p, seed=args.seed
        )
        return SamplingParams(
            **settings,
            structured_outputs=StructuredOutputsParams(json=schema) if schema else None,
        )

    def chat(messages: list[list[dict[str, str]]], params: list[Any]) -> list[Any]:
        return llm.chat(messages, params, chat_template_kwargs={"enable_thinking": False})

    requests = read_requests(args.requests)
    if args.resume:
        requests = pending(requests, args.responses)
    if not args.resume:
        args.responses.write_text("", encoding="utf-8")

    def sink(rows: list[dict[str, Any]]) -> None:
        with args.responses.open("a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    run_in_chunks(requests, lambda chunk: answer(chunk, chat, make_params), sink, args.chunk_size)
    meta = run_meta(
        model=args.model,
        revision=args.revision,
        dtype=args.dtype,
        tensor_parallel_size=args.tensor_parallel_size,
        gpu=torch.cuda.get_device_name(0),
        vllm_version=vllm.__version__,
        n_requests=len(requests),
        decoding=decoding(args.temperature, args.top_p, args.seed),
    )
    meta["attention_backend"] = args.attention_backend
    meta["text_only"] = args.text_only
    meta["max_triton_tile"] = args.max_triton_tile
    meta_path = args.responses.with_name("run_meta.json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"{len(requests)} responses written to {args.responses}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
