"""Re-check the results registry against the run files (PLAN §9 traceability rule).

Every reported number comes from a registry entry, and every entry was copied from
``<run>/<defense>/score.jsonl`` files by ``purelane-bench register``. Two checks per score record:

1. **File:** some ``score.jsonl`` under the given roots holds a record equal to the registered
   one. Records are matched by content, because one run, defense and generator can be scored
   by several judges (``-j2``, ``-j21``, ``-oss`` copies) that share the same keys.
2. **Rescore** (optional): the matched directory is scored again from its stored stage files
   with today's code (:func:`~purelane_bench.pipeline.score.score_stage`), and every registered
   metric, interval, count and the error count must come out the same. Metrics the code added
   later (new slices) are ignored. Directories without the stage files are reported, not failed.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from purelane_bench.eval.registry import RegistryEntry
from purelane_bench.pipeline.formats import MetricValue, ScoreRecord
from purelane_bench.pipeline.score import SNAPSHOT_FILES, STAGE_FILES, score_stage
from purelane_bench.schema import read_jsonl

# Rescoring on another machine may differ in the last bits of a float sum; nothing more.
REL_TOL = 1e-12
ABS_TOL = 1e-15

Key = tuple[str, str, str, str, str, str]


class Status(StrEnum):
    MATCH = "match"  # a stored score.jsonl record equals the registered one
    DIFFERS = "differs"  # records with the same keys exist, none equal
    MISSING = "missing"  # no stored record with these keys
    RESCORED = "rescored"  # rescoring reproduced every registered number
    RESCORE_DIFFERS = "rescore_differs"
    NO_INPUTS = "no_inputs"  # matched, but the stage files to rescore are not here

    @property
    def failed(self) -> bool:
        return self in {Status.DIFFERS, Status.MISSING, Status.RESCORE_DIFFERS}


@dataclass(frozen=True)
class Check:
    exp_id: str
    defense_id: str
    generator: str
    split: str
    status: Status
    path: Path | None = None
    detail: str = ""


def _key(r: ScoreRecord) -> Key:
    return (
        r.run_id,
        r.defense_id,
        r.generator.repo_id,
        r.generator.revision,
        r.split.value,
        r.benchmark_version,
    )


def index_score_files(roots: Iterable[Path]) -> dict[Key, list[tuple[Path, ScoreRecord]]]:
    """Every record of every ``<root>/<run>/<defense>/score.jsonl``, by its keys."""
    index: dict[Key, list[tuple[Path, ScoreRecord]]] = defaultdict(list)
    for root in roots:
        for path in sorted(root.glob("*/*/score.jsonl")):
            for record in read_jsonl(path, ScoreRecord):
                index[_key(record)].append((path, record))
    return index


def snapshot_dir(stage: Path, roots: Sequence[Path], run_id: str) -> Path | None:
    """Where the run snapshot for ``stage`` is: its own run directory, else ``<root>/<run_id>``
    (copies such as ``-oss`` or ``-dm`` that share one prepared run)."""
    for candidate in [stage.parent, *(root / run_id for root in roots)]:
        if all((candidate / f).exists() for f in SNAPSHOT_FILES):
            return candidate
    return None


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)


def compare(registered: ScoreRecord, rescored: ScoreRecord) -> str:
    """Empty when every registered number is reproduced, else the first difference."""
    if registered.error_count != rescored.error_count:
        return f"error_count {registered.error_count} -> {rescored.error_count}"
    got: dict[tuple[str, str], MetricValue] = {(m.name, m.slice): m for m in rescored.metrics}
    for m in registered.metrics:
        new = got.get((m.name, m.slice))
        label = m.name if m.slice == "all" else f"{m.name}[{m.slice}]"
        if new is None:
            return f"{label} is no longer computed"
        if m.n != new.n:
            return f"{label} n {m.n} -> {new.n}"
        for field in ("value", "ci_low", "ci_high"):
            if not _close(getattr(m, field), getattr(new, field)):
                return f"{label} {field} {getattr(m, field)} -> {getattr(new, field)}"
    return ""


Rescorer = Callable[[Path, Path, str], list[ScoreRecord]]


def _rescore(stage: Path, snapshot: Path, benchmark_version: str) -> list[ScoreRecord]:
    return score_stage(stage, benchmark_version=benchmark_version, snapshot=snapshot)


def verify(
    entries: Sequence[RegistryEntry],
    roots: Sequence[Path],
    *,
    rescore: bool = False,
    jobs: int = 1,
    rescorer: Rescorer = _rescore,
) -> list[Check]:
    """One :class:`Check` per score record of ``entries``, in registry order."""
    index = index_score_files(roots)
    checks: list[Check] = []
    to_rescore: dict[tuple[Path, Path, str], list[int]] = defaultdict(list)
    for entry in entries:
        for record in entry.scores:
            base = Check(
                entry.exp_id,
                record.defense_id,
                record.generator.repo_id,
                record.split.value,
                Status.MISSING,
            )
            stored = index.get(_key(record), [])
            path = next((p for p, r in stored if r == record), None)
            if path is None:
                status = Status.DIFFERS if stored else Status.MISSING
                where = ", ".join(sorted({str(p) for p, _ in stored}))
                checks.append(_with(base, status, None, where and f"stored in {where}"))
                continue
            stage = path.parent
            snapshot = snapshot_dir(stage, roots, record.run_id)
            if not rescore:
                checks.append(_with(base, Status.MATCH, path))
            elif snapshot is None or not all((stage / f).exists() for f in STAGE_FILES):
                checks.append(_with(base, Status.NO_INPUTS, path))
            else:
                checks.append(_with(base, Status.MATCH, path))
                to_rescore[(stage, snapshot, record.benchmark_version)].append(len(checks) - 1)
    if not to_rescore:
        return checks
    tasks = list(to_rescore)
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(rescorer, *zip(*tasks, strict=True)))
    else:
        results = [rescorer(*t) for t in tasks]
    records = [r for e in entries for r in e.scores]  # one check per record, same order
    for task, new in zip(tasks, results, strict=True):
        by_key = {_key(r): r for r in new}
        for i in to_rescore[task]:
            record = records[i]
            got = by_key.get(_key(record))
            if got is None:
                diff = "rescoring produced no record for this generator"
            else:
                diff = compare(record, got)
            status = Status.RESCORE_DIFFERS if diff else Status.RESCORED
            checks[i] = _with(checks[i], status, checks[i].path, diff)
    return checks


def _with(check: Check, status: Status, path: Path | None, detail: str = "") -> Check:
    return Check(check.exp_id, check.defense_id, check.generator, check.split, status, path, detail)


def summarize_checks(checks: Sequence[Check]) -> dict[str, dict[str, int]]:
    """Counts of each status per exp_id, in registry order."""
    out: dict[str, dict[str, int]] = {}
    for c in checks:
        counts = out.setdefault(c.exp_id, {})
        counts[c.status.value] = counts.get(c.status.value, 0) + 1
    return out
