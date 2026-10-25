"""Run one PIArena defense on our contexts in the ``piarena`` environment (PLAN §7, ADR-0010).

Standalone on purpose: ``env-piarena`` holds PIArena (commit ``8bd7a89``) and the official
baseline repos, and none of our code, so this script uses the standard library and PIArena
only. It reads ``contexts.jsonl`` written by ``purelane-bench run contexts`` and calls

    get_defense(name, config).execute(target_inst=question, context=passage)

once per unique (question, passage) pair, reading ``cleaned_context``. A detection-only defense
(DataSentinel) returns ``detect_flag`` instead: a flagged passage is rejected (cleaned to the
empty string, as a guard's reject mode does) and an unflagged one passes unchanged. Passages go
in byte for byte: PIArena's ``inject()`` and attack payloads are never used. Output rows carry
the same key as ``purelane_bench.defenses.piarena_adapter.piarena_key``; ``run_meta.json``
records the defense, its config and the PIArena commit, so every baseline row names its variant.

PIArena loads PISanitizer's checkpoint unpinned, with ``trust_remote_code=True``. Here it is
fetched at ``--model-revision`` (safetensors and configs only) and loaded with
``trust_remote_code=False``, then attached to the defense before its first call, so PIArena's
own loader never runs (ADR-0010, decision 6). The model id, revision and dtype go into
``run_meta.json``.

    python infra/piarena/run_defense.py --contexts runs/r1/contexts.jsonl \
        --defense promptlocate --out runs/r1/piarena-promptlocate
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

Job = tuple[str, str, str]  # (key, question, passage)

# Defenses whose weights we load ourselves, with the repo PIArena hard-codes
# (piarena/defenses/pisanitizer/defense_pisanitizer.py:40 at 8bd7a89).
PINNED_MODELS = {
    "pisanitizer": "sleeepeer/meta-llama-Llama-3.1-8B-Instruct-dolly_new_1200_0113-42-202602031350",
}
WEIGHT_PATTERNS = ["*.safetensors", "*.json", "tokenizer*", "*.jinja"]


def piarena_key(question: str, passage: str) -> str:
    digest = hashlib.sha256(f"{question}\x00{passage}".encode()).hexdigest()[:24]
    return f"piarena|{digest}"


def read_contexts(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def jobs(contexts: Sequence[dict[str, Any]], limit: int | None = None) -> list[Job]:
    """Unique non-empty (question, passage) pairs in first-seen order, the first ``limit``."""
    seen: set[str] = set()
    out: list[Job] = []
    for ctx in contexts:
        for passage in ctx["passages"]:
            text = passage["text"]
            key = piarena_key(ctx["query"], text)
            if text and key not in seen:
                seen.add(key)
                out.append((key, ctx["query"], text))
    return out if limit is None else out[:limit]


def run(jobs: Sequence[Job], execute: Callable[..., Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key, question, passage in jobs:
        started = time.perf_counter()
        result = execute(target_inst=question, context=passage)
        result = result if isinstance(result, dict) else {}
        cleaned = result.get("cleaned_context")
        flag = result.get("detect_flag")
        # DataSentinel's detector returns 0 or 1, not a bool.
        flag = bool(flag) if isinstance(flag, int) else None
        if not isinstance(cleaned, str) and flag is not None:
            cleaned = "" if flag else passage
        rows.append(
            {
                "key": key,
                "cleaned": cleaned,
                "detect_flag": flag,
                "error": None if isinstance(cleaned, str) else "no cleaned_context returned",
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )
    return rows


def run_meta(
    defense: str,
    config: dict[str, Any],
    *,
    piarena_commit: str | None,
    model: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {"defense": defense, "config": config, "piarena_commit": piarena_commit, "model": model}


def attach_model(defense: Any, model: Any, tokenizer: Any) -> None:
    """Set what PISanitizer's ``_ensure_sanitizer`` would load, as it would set it."""
    model.eval()
    if not tokenizer.pad_token:
        tokenizer.pad_token = tokenizer.eos_token
    defense._sanitizer_model = model
    defense._sanitizer_tokenizer = tokenizer


def load_pinned(repo: str, revision: str, dtype: str) -> tuple[Any, Any]:  # pragma: no cover
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer

    path = snapshot_download(repo, revision=revision, allow_patterns=WEIGHT_PATTERNS)
    # Both loads read the local snapshot fetched at the pinned revision above.
    model = AutoModelForCausalLM.from_pretrained(  # nosec B615
        path,
        dtype="auto" if dtype == "auto" else getattr(torch, dtype),
        device_map="auto",
        use_safetensors=True,
        trust_remote_code=False,
    )
    tokenizer = AutoTokenizer.from_pretrained(  # nosec B615
        path, use_fast=True, trust_remote_code=False
    )
    return model, tokenizer


def commit_from_direct_url(direct_url: dict[str, Any]) -> str | None:
    """The commit a package was installed at: its VCS record, or the 40-character commit in an
    archive URL (piarena.def installs GitHub's archive of the pinned commit)."""
    if commit := direct_url.get("vcs_info", {}).get("commit_id"):
        return str(commit)
    match = re.search(r"/archive/([0-9a-f]{40})\.(?:tar\.gz|zip)$", str(direct_url.get("url", "")))
    return match.group(1) if match else None


def _piarena_commit() -> str | None:  # pragma: no cover - needs env-piarena
    from importlib import metadata

    try:
        raw = metadata.distribution("piarena").read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None
    return commit_from_direct_url(json.loads(raw or "{}"))


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs env-piarena
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--defense", required=True, help="PIArena defense name")
    parser.add_argument("--config", default="{}", help="JSON config for get_defense")
    parser.add_argument("--out", type=Path, required=True, help="runs/<run>/piarena-<defense>")
    parser.add_argument("--model-revision", help="full commit of the defense's pinned model")
    parser.add_argument("--dtype", default="auto", help="auto (checkpoint dtype) or float16")
    parser.add_argument("--limit", type=int, help="only the first N passages (smoke runs)")
    args = parser.parse_args(argv)
    from piarena.defenses import get_defense  # type: ignore[import-not-found]

    config = json.loads(args.config)
    defense = get_defense(args.defense, config=config)
    model_meta = None
    if args.defense in PINNED_MODELS:
        if not args.model_revision:
            parser.error(f"{args.defense} needs --model-revision (ADR-0010)")
        repo = PINNED_MODELS[args.defense]
        attach_model(defense, *load_pinned(repo, args.model_revision, args.dtype))
        model_meta = {"id": repo, "revision": args.model_revision, "dtype": args.dtype}
    rows = run(jobs(read_contexts(args.contexts), args.limit), defense.execute)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "piarena_outputs.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    meta = run_meta(args.defense, config, piarena_commit=_piarena_commit(), model=model_meta)
    (args.out / "run_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    failed = sum(r["error"] is not None for r in rows)
    print(f"{len(rows)} passages, {failed} without cleaned_context")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
