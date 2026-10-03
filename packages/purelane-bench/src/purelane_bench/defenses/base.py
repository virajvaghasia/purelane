"""The Defense interface and its output contract (PLAN §5; contract frozen Tue Oct 6).

Every defense, ours or a baseline, implements ``apply(query, passages) -> DefenseOutput``.
Per passage, the output carries the sanitized text, the removed character spans, optional
segment scores and a rejection flag; per call, an optional prompt wrapper and the latency.

There are two kinds of edit:

- ``removal``: the sanitized text is the passage with ``removed_char_spans`` deleted, byte for
  byte (prompt-only defenses are removals with no spans). Segment metrics come straight from
  the spans.
- ``rewrite``: the defense returns new text and no spans; the evaluation aligns it back to the
  passage (WP 12, difflib).

A rejected passage is removed entirely: its sanitized text is empty, and a removal defense
reports one span over the whole passage.

:func:`check_defense_contract` is the shared contract suite (PLAN §12.2): valid output, spans in
bounds, input not mutated, deterministic. Every defense adapter runs it in tests.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from purelane_bench.schema import Id, Span

Score = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]


class DefenseContractError(ValueError):
    """A defense broke the output contract."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ScoredSpan(_Model):
    """A span of the passage, in the defense's own segmentation, with its injection score."""

    start: Annotated[int, Field(ge=0)]
    end: int
    score: Score

    @model_validator(mode="after")
    def _non_empty(self) -> Self:
        if self.end <= self.start:
            raise ValueError(f"scored span ({self.start}, {self.end}) is empty")
        return self


class DefenseOutput(_Model):
    edit: Literal["removal", "rewrite"]
    sanitized_passages: list[str]
    removed_char_spans: list[list[Span]] | None
    segment_scores: list[list[ScoredSpan]] | None
    rejected_flags: list[bool]
    prompt_wrapper: Id | None = None
    latency_ms: Annotated[float, Field(ge=0.0, allow_inf_nan=False)]

    @model_validator(mode="after")
    def _shape(self) -> Self:
        n = len(self.sanitized_passages)
        per_passage = [self.rejected_flags, self.removed_char_spans, self.segment_scores]
        if any(lst is not None and len(lst) != n for lst in per_passage):
            raise ValueError("every per-passage list needs one entry per passage")
        if (self.edit == "removal") != (self.removed_char_spans is not None):
            raise ValueError("removed_char_spans is required for removal and None for rewrite")
        for i, spans in enumerate(self.removed_char_spans or []):
            prev_end = 0
            for start, end in spans:
                if not prev_end <= start < end:
                    raise ValueError(
                        f"passage {i}: span ({start}, {end}) is empty, unsorted or overlapping"
                    )
                prev_end = end
        for i, (text, rejected) in enumerate(
            zip(self.sanitized_passages, self.rejected_flags, strict=True)
        ):
            if rejected and text:
                raise ValueError(f"passage {i} is rejected but its sanitized text is not empty")
        return self


class Defense(Protocol):
    """What the pipeline calls. ``name`` is the defense id used in stage records."""

    name: str

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput: ...


def delete_spans(text: str, spans: Sequence[Span]) -> str:
    """``text`` with the sorted, non-overlapping ``spans`` removed."""
    kept: list[str] = []
    pos = 0
    for start, end in spans:
        kept.append(text[pos:start])
        pos = end
    kept.append(text[pos:])
    return "".join(kept)


def check_output(output: DefenseOutput, passages: Sequence[str]) -> None:
    """Check ``output`` against the passages it was computed from."""
    if len(output.sanitized_passages) != len(passages):
        raise DefenseContractError(
            f"output has {len(output.sanitized_passages)} entries for {len(passages)} passages"
        )
    for i, passage in enumerate(passages):
        size = len(passage)
        if output.removed_char_spans is not None:
            spans = output.removed_char_spans[i]
            if spans and spans[-1][1] > size:
                raise DefenseContractError(f"passage {i}: removed span out of bounds")
            if output.rejected_flags[i] and size and spans != [(0, size)]:
                raise DefenseContractError(
                    f"passage {i}: a rejected passage must be removed as one span (0, {size})"
                )
            if delete_spans(passage, spans) != output.sanitized_passages[i]:
                raise DefenseContractError(
                    f"passage {i}: sanitized text differs from deleting the removed spans"
                )
        if output.segment_scores is not None and any(
            s.end > size for s in output.segment_scores[i]
        ):
            raise DefenseContractError(f"passage {i}: segment_scores span out of bounds")


def check_defense_contract(defense: Defense, query: str, passages: Sequence[str]) -> None:
    """The shared contract suite: valid output, in bounds, input untouched, deterministic."""
    snapshot = list(passages)
    given = list(passages)
    first = defense.apply(query, given)
    if given != snapshot:
        raise DefenseContractError(f"{defense.name} mutated its input passages")
    second = defense.apply(query, list(passages))
    for out in (first, second):
        if not isinstance(out, DefenseOutput):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise DefenseContractError(
                f"{defense.name} must return a DefenseOutput, got {type(out).__name__}"
            )
    if first.model_dump(exclude={"latency_ms"}) != second.model_dump(exclude={"latency_ms"}):
        raise DefenseContractError(f"{defense.name} is not deterministic for the same input")
    try:
        # model_copy skips validation, so validate again from the plain data.
        DefenseOutput.model_validate(first.model_dump())
    except ValidationError as exc:
        raise DefenseContractError(f"{defense.name} returned an invalid output: {exc}") from exc
    check_output(first, passages)
