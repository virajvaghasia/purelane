"""PIArena defenses as rewrite defenses over precomputed outputs (PLAN §7 T1, ADR-0010).

``infra/piarena/run_defense.py`` runs a PIArena defense in ``env-piarena`` and writes
``runs/<run>/piarena-<defense>/piarena_outputs.jsonl``; :class:`PiarenaDefense` serves those
rows to the sanitize stage. Outputs are rewrites (``cleaned_context`` text), aligned back to
the passage by the evaluation. Rows are keyed by (question, passage), since DataFilter and
PromptLocate read the question. A missing row or a failed call is a stage error.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from purelane_bench.defenses.base import DefenseOutput

PREFIX = "piarena-"


def piarena_key(question: str, passage: str) -> str:
    """Must match ``piarena_key`` in ``infra/piarena/run_defense.py`` (tested)."""
    digest = hashlib.sha256(f"{question}\x00{passage}".encode()).hexdigest()[:24]
    return f"piarena|{digest}"


class PiarenaDefense:
    def __init__(self, name: str, rows: Iterable[Mapping[str, Any]]) -> None:
        self.name = name
        self._rows = {str(r["key"]): r for r in rows}

    def _clean(self, query: str, passage: str) -> str:
        if not passage:
            return ""
        row = self._rows.get(piarena_key(query, passage))
        if row is None:
            raise ValueError(f"no PIArena output for {piarena_key(query, passage)}")
        if row.get("error") or not isinstance(row.get("cleaned"), str):
            raise ValueError(f"PIArena failed on {row['key']}: {row.get('error')}")
        return str(row["cleaned"]).strip()

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        started = time.perf_counter()
        cleaned = [self._clean(query, p) for p in passages]
        return DefenseOutput(
            edit="rewrite",
            sanitized_passages=cleaned,
            removed_char_spans=None,
            segment_scores=None,
            rejected_flags=[bool(p) and not c for p, c in zip(passages, cleaned, strict=True)],
            latency_ms=(time.perf_counter() - started) * 1000,
        )
