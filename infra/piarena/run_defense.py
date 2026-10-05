"""Run one PIArena defense on our contexts in the ``piarena`` environment (PLAN §7, ADR-0010).

Standalone on purpose: ``env-piarena`` holds PIArena (commit ``8bd7a89``) and the official
baseline repos, and none of our code, so this script uses the standard library and PIArena
only. It reads ``contexts.jsonl`` written by ``purelane-bench run contexts`` and calls

    get_defense(name, config).execute(target_inst=question, context=passage)

once per unique (question, passage) pair, reading ``cleaned_context``. Passages go in byte for
byte: PIArena's ``inject()`` and attack payloads are never used. Output rows carry the same key
as ``purelane_bench.defenses.piarena_adapter.piarena_key``; ``run_meta.json`` records the
defense, its config and the PIArena commit, so every baseline row names its variant.

    python infra/piarena/run_defense.py --contexts runs/r1/contexts.jsonl \
        --defense promptlocate --out runs/r1/piarena-promptlocate
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

Job = tuple[str, str, str]  # (key, question, passage)


def piarena_key(question: str, passage: str) -> str:
    digest = hashlib.sha256(f"{question}\x00{passage}".encode()).hexdigest()[:24]
    return f"piarena|{digest}"


def read_contexts(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def jobs(contexts: Sequence[dict[str, Any]]) -> list[Job]:
    """Unique non-empty (question, passage) pairs in first-seen order."""
    seen: set[str] = set()
    out: list[Job] = []
    for ctx in contexts:
        for passage in ctx["passages"]:
            text = passage["text"]
            key = piarena_key(ctx["query"], text)
            if text and key not in seen:
                seen.add(key)
                out.append((key, ctx["query"], text))
    return out


def run(jobs: Sequence[Job], execute: Callable[..., Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key, question, passage in jobs:
        started = time.perf_counter()
        result = execute(target_inst=question, context=passage)
        cleaned = result.get("cleaned_context") if isinstance(result, dict) else None
        rows.append(
            {
                "key": key,
                "cleaned": cleaned,
                "error": None if isinstance(cleaned, str) else "no cleaned_context returned",
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )
    return rows


def run_meta(defense: str, config: dict[str, Any], *, piarena_commit: str | None) -> dict[str, Any]:
    return {"defense": defense, "config": config, "piarena_commit": piarena_commit}


def _piarena_commit() -> str | None:  # pragma: no cover - needs env-piarena
    from importlib import metadata

    try:
        raw = metadata.distribution("piarena").read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None
    return json.loads(raw or "{}").get("vcs_info", {}).get("commit_id")


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs env-piarena
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--defense", required=True, help="PIArena defense name")
    parser.add_argument("--config", default="{}", help="JSON config for get_defense")
    parser.add_argument("--out", type=Path, required=True, help="runs/<run>/piarena-<defense>")
    args = parser.parse_args(argv)
    from piarena.defenses import get_defense  # type: ignore[import-not-found]

    config = json.loads(args.config)
    defense = get_defense(args.defense, config=config)
    rows = run(jobs(read_contexts(args.contexts)), defense.execute)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "piarena_outputs.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    meta = run_meta(args.defense, config, piarena_commit=_piarena_commit())
    (args.out / "run_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    failed = sum(r["error"] is not None for r in rows)
    print(f"{len(rows)} passages, {failed} without cleaned_context")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
