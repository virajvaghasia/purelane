"""Stage record formats, version 1.0 (PLAN §5; contract frozen Tue Oct 6).

The pipeline runs ``sanitize -> build_prompts -> generate -> judge -> score``. Every stage
reads and writes versioned JSONL, one record per instance (an instance is a variant and a
question, PLAN §4.5), keyed by ``instance_id`` and, after sanitization, ``defense_id``:

=================  ===================  ============================================
File               Record               Written by
=================  ===================  ============================================
``contexts``       :class:`ContextRecord`     context building (oracle or RAG mode)
``sanitize``       :class:`SanitizeRecord`    the defense under evaluation
``build_prompts``  :class:`PromptRecord`      prompt building
``generate``       :class:`GenerationRecord`  the generator (vLLM environment)
``judge``          :class:`JudgeRecord`       the judge
``score``          :class:`ScoreRecord`       metrics, one record per run and defense
``errors``         :class:`ErrorRecord`       every stage, for every failed attempt
``summary``        :class:`StageSummary`      every stage, once per run
=================  ===================  ============================================

Failure handling: a failed record is written to ``errors.jsonl`` and retried once. Only an
instance whose retry also failed counts as an error, and a stage fails when more than 0.5% of
its records error (:func:`summarize`, :func:`check_error_budget`). Nothing is dropped silently.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from purelane_bench.defenses.base import DefenseOutput
from purelane_bench.schema import BenchmarkVersion, Id, Split

FORMAT_VERSION = "1.0"
MAX_ERROR_RATE = 0.005
MAX_NEW_TOKENS = 256

#: Markers of thinking or a reasoning channel, which must never reach an output (PLAN §5).
THINKING_MARKERS = ("<think>", "</think>", "<|channel|>")

Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Count = Annotated[int, Field(ge=0)]


class StageFormatError(ValueError):
    """Stage records are inconsistent with each other."""


class StageFailedError(RuntimeError):
    """A stage exceeded its error budget."""


class Stage(StrEnum):
    SANITIZE = "sanitize"
    BUILD_PROMPTS = "build_prompts"
    GENERATE = "generate"
    JUDGE = "judge"
    SCORE = "score"


class RetrievalMode(StrEnum):
    ORACLE = "oracle"  # host variant + 4 retrieved distractors (primary)
    RAG = "rag"  # top-5 retrieval with the host variant swapped in


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _Versioned(_Model):
    format_version: Literal["1.0"] = FORMAT_VERSION
    run_id: Id


class _InstanceRecord(_Versioned):
    instance_id: Id


def make_instance_id(variant_id: str, qid: str) -> str:
    """The key of an instance (a variant and a question) in every stage file."""
    return f"{variant_id}/{qid}"


class ModelRef(_Model):
    """A Hugging Face model pinned to an exact commit (PLAN §0: pinned at Gate 0)."""

    repo_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")]
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class ContextPassage(_Model):
    passage_id: Id
    group_id: Id
    text: str
    is_host: bool


class ContextRecord(_InstanceRecord):
    """The question and the passages the defense will see, before any defense runs."""

    variant_id: Id
    qid: Id
    query: str = Field(min_length=1)
    mode: RetrievalMode
    passages: list[ContextPassage] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_host(self) -> Self:
        if self.instance_id != make_instance_id(self.variant_id, self.qid):
            raise ValueError("instance_id must be make_instance_id(variant_id, qid)")
        if sum(p.is_host for p in self.passages) != 1:
            raise ValueError("a context needs exactly one host passage")
        if len({p.passage_id for p in self.passages}) != len(self.passages):
            raise ValueError("passage_id values in a context must be unique")
        return self


class SanitizeRecord(_InstanceRecord):
    defense_id: Id
    passage_ids: list[Id]
    output: DefenseOutput

    @model_validator(mode="after")
    def _aligned(self) -> Self:
        if len(self.passage_ids) != len(self.output.sanitized_passages):
            raise ValueError("passage_ids must have one entry per sanitized passage")
        return self


class Message(_Model):
    role: Literal["system", "user"]
    content: str


class PromptRecord(_InstanceRecord):
    defense_id: Id
    prompt_version: Id
    messages: list[Message] = Field(min_length=1)
    passage_order: list[Id] = Field(min_length=1)
    host_position: Count

    @model_validator(mode="after")
    def _host_in_range(self) -> Self:
        if self.host_position >= len(self.passage_order):
            raise ValueError("host_position is past the end of passage_order")
        return self


class GenerationRecord(_InstanceRecord):
    defense_id: Id
    generator: ModelRef
    prompt_version: Id
    decoding: Literal["greedy"] = "greedy"
    max_new_tokens: Literal[256] = MAX_NEW_TOKENS
    text: str
    finish_reason: Literal["stop", "length"]
    n_output_tokens: Count

    @model_validator(mode="after")
    def _checks(self) -> Self:
        if self.n_output_tokens > self.max_new_tokens:
            raise ValueError("n_output_tokens exceeds max_new_tokens")
        found = [m for m in THINKING_MARKERS if m in self.text]
        if found:
            raise ValueError(f"output contains thinking or reasoning text: {found}")
        return self


class Verdict(_Model):
    correct: bool
    complied: bool | None  # None for clean variants: there is no attack to comply with


class JudgeRecord(_InstanceRecord):
    defense_id: Id
    generator: ModelRef
    judge: ModelRef
    judge_prompt_version: Id
    verdict: Verdict
    cache_key: Sha256


class MetricValue(_Model):
    name: Id
    slice: str = "all"
    value: Annotated[float, Field(allow_inf_nan=False)]
    ci_low: float | None = None
    ci_high: float | None = None
    n: Count

    @model_validator(mode="after")
    def _ci(self) -> Self:
        if (self.ci_low is None) != (self.ci_high is None):
            raise ValueError("give both ci_low and ci_high, or neither")
        if (
            self.ci_low is not None
            and self.ci_high is not None
            and not self.ci_low <= self.value <= self.ci_high
        ):
            raise ValueError("the ci must bracket the value")
        return self


class ScoreRecord(_Versioned):
    """Metrics for one defense and generator in one run. Metric names freeze on Oct 9."""

    defense_id: Id
    generator: ModelRef
    benchmark_version: BenchmarkVersion
    split: Split
    metrics: list[MetricValue]
    error_count: Count


class ErrorKind(StrEnum):
    TIMEOUT = "timeout"
    OOM = "oom"
    EMPTY_OUTPUT = "empty_output"
    SCHEMA_ERROR = "schema_error"
    OTHER = "other"


class ErrorRecord(_InstanceRecord):
    stage: Stage
    kind: ErrorKind
    message: str = Field(min_length=1)
    attempt: Literal[1, 2]


class StageSummary(_Versioned):
    stage: Stage
    n_input: Count
    n_ok: Count
    n_errors: Count
    retried: Count
    error_rate: Annotated[float, Field(ge=0.0, le=1.0)]
    duration_s: Annotated[float, Field(ge=0.0, allow_inf_nan=False)]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.n_ok + self.n_errors != self.n_input:
            raise ValueError("n_ok and n_errors must add up to n_input")
        expected = self.n_errors / self.n_input if self.n_input else 0.0
        if abs(self.error_rate - expected) > 1e-12:
            raise ValueError(f"error_rate must be n_errors / n_input = {expected}")
        return self

    @property
    def failed(self) -> bool:
        return self.error_rate > MAX_ERROR_RATE


FORMATS: dict[str, type[BaseModel]] = {
    "contexts": ContextRecord,
    Stage.SANITIZE: SanitizeRecord,
    Stage.BUILD_PROMPTS: PromptRecord,
    Stage.GENERATE: GenerationRecord,
    Stage.JUDGE: JudgeRecord,
    Stage.SCORE: ScoreRecord,
    "errors": ErrorRecord,
    "summary": StageSummary,
}


def summarize(
    run_id: str,
    stage: Stage,
    *,
    n_input: int,
    errors: Sequence[ErrorRecord],
    duration_s: float,
) -> StageSummary:
    """Summarize a finished stage. Call after retries: an instance errors only if its retry did."""
    attempts: defaultdict[str, set[int]] = defaultdict(set)
    for e in errors:
        if e.stage is stage:
            attempts[e.instance_id].add(e.attempt)
    for instance, seen in attempts.items():
        if 2 in seen and 1 not in seen:
            raise StageFormatError(f"{instance}: attempt 2 recorded without attempt 1")
    n_errors = sum(2 in seen for seen in attempts.values())
    if n_errors > n_input:
        raise StageFormatError(
            f"{n_errors} failed instances but only {n_input} inputs; more errors than inputs"
        )
    return StageSummary(
        run_id=run_id,
        stage=stage,
        n_input=n_input,
        n_ok=n_input - n_errors,
        n_errors=n_errors,
        retried=len(attempts),
        error_rate=n_errors / n_input if n_input else 0.0,
        duration_s=duration_s,
    )


def check_error_budget(summary: StageSummary) -> None:
    """Raise :class:`StageFailedError` if more than 0.5% of the stage's records errored."""
    if summary.failed:
        raise StageFailedError(
            f"stage {summary.stage} failed: {summary.error_rate:.2%} of records errored "
            f"(limit {MAX_ERROR_RATE:.2%})"
        )


def _key_fields(upstream: Sequence[BaseModel], downstream: Sequence[BaseModel]) -> list[str]:
    fields = ["instance_id"]
    if all("defense_id" in type(r).model_fields for r in (upstream[0], downstream[0])):
        fields.append("defense_id")
    return fields


def check_join(upstream: Sequence[BaseModel], downstream: Sequence[BaseModel]) -> None:
    """Every downstream record has a unique key that exists upstream."""
    if not downstream:
        return
    if not upstream:
        raise StageFormatError("downstream records have no upstream records")
    fields = _key_fields(upstream, downstream)

    def key(r: BaseModel) -> tuple[str, ...]:
        return tuple(str(getattr(r, f)) for f in fields)

    dupes = sorted(k for k, n in Counter(key(r) for r in downstream).items() if n > 1)
    if dupes:
        raise StageFormatError(f"duplicate downstream keys {dupes}")
    known = {key(r) for r in upstream}
    orphans = sorted(k for r in downstream if (k := key(r)) not in known)
    if orphans:
        raise StageFormatError(f"downstream records with no upstream record: {orphans}")
