"""score_run on a small, varied run, checked against a stored result (tests/unit/golden/).

The other score tests check single metrics. This one pins every metric, slice, count and
bootstrap interval at once, so a change to how instances are counted, how clusters are passed
to the bootstrap, or which scores feed a detection metric shows up. A real change to scoring
updates the file on purpose: PURELANE_UPDATE_GOLDEN=1 pytest tests/unit/test_score_golden.py,
then review the diff.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from purelane_bench.pipeline.score import score_run
from score_run_fixture import build_inputs

GOLDEN = Path(__file__).parent / "golden" / "score_run.json"


def _run() -> list[dict[str, Any]]:
    infos, variants, ctxs, sans, gens, verdicts, baseline, _ = build_inputs()
    records = score_run(
        infos,
        variants,
        ctxs,
        sans,
        gens,
        verdicts,
        benchmark_version="1.0",
        seed=0,
        error_count=2,
        succeeds_without_defense=baseline,
    )
    return [r.model_dump(mode="json") for r in records]


def test_score_run_matches_the_stored_result() -> None:
    got = _run()
    if os.environ.get("PURELANE_UPDATE_GOLDEN") == "1":  # pragma: no cover - manual refresh
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))
