"""Running a stage over its records (PLAN §5 failure handling).

Every record is attempted, and a failure is written as an :class:`ErrorRecord` (attempt 1)
and retried once; a second failure is written again (attempt 2) and the record is dropped from
the output, never silently. The summary counts only double failures as errors, and the stage
fails when more than 0.5% of its records errored.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import ValidationError

from purelane_bench.defenses.base import Defense
from purelane_bench.pipeline.formats import (
    ContextRecord,
    ErrorKind,
    ErrorRecord,
    SanitizeRecord,
    Stage,
    StageSummary,
    check_error_budget,
    summarize,
)

T = TypeVar("T")
R = TypeVar("R")


class EmptyOutputError(ValueError):
    """A model returned no usable text."""


@dataclass(frozen=True)
class StageResult(Generic[R]):
    records: list[R]
    errors: list[ErrorRecord]
    summary: StageSummary


def classify(exc: BaseException) -> ErrorKind:
    if isinstance(exc, TimeoutError):
        return ErrorKind.TIMEOUT
    if isinstance(exc, MemoryError) or "out of memory" in str(exc).lower():
        return ErrorKind.OOM
    if isinstance(exc, EmptyOutputError):
        return ErrorKind.EMPTY_OUTPUT
    if isinstance(exc, ValidationError):
        return ErrorKind.SCHEMA_ERROR
    return ErrorKind.OTHER


def run_records(
    items: Sequence[T],
    work: Callable[[T], R],
    *,
    run_id: str,
    stage: Stage,
    key: Callable[[T], str],
    check_budget: bool = True,
) -> StageResult[R]:
    started = time.perf_counter()
    records: list[R] = []
    errors: list[ErrorRecord] = []
    for item in items:
        for attempt in (1, 2):
            try:
                records.append(work(item))
                break
            except Exception as exc:
                errors.append(
                    ErrorRecord(
                        run_id=run_id,
                        stage=stage,
                        instance_id=key(item),
                        kind=classify(exc),
                        message=(str(exc) or type(exc).__name__)[:2000],
                        attempt=attempt,
                    )
                )
    summary = summarize(
        run_id, stage, n_input=len(items), errors=errors, duration_s=time.perf_counter() - started
    )
    if check_budget:
        check_error_budget(summary)
    return StageResult(records=records, errors=errors, summary=summary)


def sanitize_stage(
    contexts: Sequence[ContextRecord], defense: Defense, *, run_id: str, check_budget: bool = True
) -> StageResult[SanitizeRecord]:
    def work(ctx: ContextRecord) -> SanitizeRecord:
        return SanitizeRecord(
            run_id=run_id,
            instance_id=ctx.instance_id,
            defense_id=defense.name,
            passage_ids=[p.passage_id for p in ctx.passages],
            output=defense.apply(ctx.query, [p.text for p in ctx.passages]),
        )

    return run_records(
        contexts,
        work,
        run_id=run_id,
        stage=Stage.SANITIZE,
        key=lambda c: c.instance_id,
        check_budget=check_budget,
    )
