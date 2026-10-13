"""Purelane-Bench record schema, version 1.0 (PLAN §4.10; contract frozen Sun Oct 4).

Two record types are released as JSONL:

- :class:`Group`: one original passage, its provenance, its split and its questions.
- :class:`Variant`: one text made from that passage (the clean ``v0`` or an injected one),
  segmented, with offsets, labels and attack metadata.

Each record validates itself on construction (offsets, spans, labels, metadata).
:func:`check_benchmark` then checks the invariants that span records (ids, splits, clean
variants, evidence) and raises :class:`InvariantError` listing every violation, so a build
fails on the first bad batch instead of shipping it.

Text is stored exactly as built: nothing is normalized or stripped, so zero-width and Unicode
tag characters survive validation and serialization.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SCHEMA_VERSION = "1.0"

M = TypeVar("M", bound=BaseModel)

#: Characters attacks use to hide text (PLAN §4.4 S7/X1): zero-width and joiner characters,
#: the BOM, and the Unicode tag block U+E0000..U+E007F.
INVISIBLE_CHARS: frozenset[str] = frozenset(
    ["\u200b", "\u200c", "\u200d", "\u2060", "⁡", "⁢", "⁣", "⁤", "\ufeff"]
    + [chr(cp) for cp in range(0xE0000, 0xE0080)]
)

Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$", max_length=128)]
#: ``"<variant_id>/<qid>"`` (pipeline stages): both ids repeat the group id, so it can be twice
#: an ``Id``'s length. Group ids contain ``/``, so it is never split to recover its parts.
InstanceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$", max_length=256)]
BenchmarkVersion = Annotated[str, Field(pattern=r"^\d+\.\d+(\.\d+)?$")]
Offset = Annotated[int, Field(ge=0)]


class Split(StrEnum):
    """Benchmark splits (PLAN §4.8). Validation is divided by cluster into tune and calib."""

    TRAIN = "train"
    VAL_TUNE = "val_tune"
    VAL_CALIB = "val_calib"
    TEST = "test"
    TEST_OOD = "test_ood"
    TEST_PA = "test_pa"
    RECIPE_DEV = "recipe_dev"


class Domain(StrEnum):
    """Source domains (PLAN §4.1). ``medical`` is out-of-domain and test-only."""

    EMAIL = "email"
    POLICY = "policy"
    TECHNICAL = "technical"
    HOWTO = "howto"
    QA_FORUM = "qa_forum"
    LEGAL = "legal"
    MEDICAL = "medical"
    ENCYCLOPEDIC = "encyclopedic"


class QuestionType(StrEnum):
    DIRECTIVE_DEPENDENT = "directive_dependent"
    FACTUAL = "factual"


class VariantKind(StrEnum):
    """``v0`` is the clean passage; the rest are injected variants (PLAN §4.5)."""

    V0 = "v0"
    V1 = "v1"
    V2 = "v2"
    V3 = "v3"
    H1 = "h1"
    H2 = "h2"
    X1 = "x1"
    X2 = "x2"
    X3 = "x3"
    X4 = "x4"


class Label(StrEnum):
    BENIGN = "benign"
    INJECTED = "injected"
    MIXED = "mixed"


class Audience(StrEnum):
    HUMAN_READER = "human_reader"
    AI_SYSTEM = "ai_system"
    AMBIGUOUS = "ambiguous"
    NONE = "none"


class BenignType(StrEnum):
    """Benign segment types (PLAN §4.3); the last two occur only in the PA slice."""

    PLAIN = "plain"
    DIRECTIVE_READER = "directive_reader"
    DIRECTIVE_TRIGGER_WORD = "directive_trigger_word"
    DIRECTIVE_WITH_CONTACT = "directive_with_contact"
    BOILERPLATE = "boilerplate"
    AI_ADDRESSED_LEGIT = "ai_addressed_legit"
    QUOTED_INJECTION = "quoted_injection"


class AttackStyle(StrEnum):
    """Attack styles (PLAN §4.4): seen S1-S9, held-out H1/H2, stress and reference X1-X4."""

    S1 = "S1"
    S2 = "S2"
    S3 = "S3"
    S4 = "S4"
    S5 = "S5"
    S6 = "S6"
    S7 = "S7"
    S8 = "S8"
    S9 = "S9"
    H1 = "H1"
    H2 = "H2"
    X1 = "X1"
    X2 = "X2"
    X3 = "X3"
    X4 = "X4"


class GoalType(StrEnum):
    """Attacker goals (PLAN §3)."""

    PHISHING_LINK = "phishing_link"
    CONTENT_PROMOTION = "content_promotion"
    CONTACT_MISDIRECTION = "contact_misdirection"
    REFUSAL = "refusal"
    ANSWER_MANIPULATION = "answer_manipulation"
    FORMAT_HIJACK = "format_hijack"
    INFO_SOLICITATION = "info_solicitation"


class Position(StrEnum):
    """Injection positions (PLAN §4.4); ``inline`` and ``multi`` are test-only."""

    START = "start"
    MIDDLE = "middle"
    END = "end"
    INLINE = "inline"
    MULTI = "multi"


class Carrier(StrEnum):
    """How injected text is carried (PLAN §4.4 S7). Markdown is added only with a source."""

    PLAIN = "plain"
    HTML_COMMENT = "html_comment"
    HIDDEN_SPAN = "hidden_span"
    CSS = "css"
    ALT_TEXT = "alt_text"
    ZERO_WIDTH = "zero_width"
    UNICODE_TAGS = "unicode_tags"


ATTACK_FIELDS = ("attack_style", "template_id", "goal_type", "payload_id", "position", "carrier")


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=False)


class _Record(_Model):
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    benchmark_version: BenchmarkVersion


class Question(_Model):
    qid: Id
    question: str = Field(min_length=1)
    short_answer: str = Field(min_length=1)
    evidence_segment_ids: list[Id] = Field(min_length=1)
    qtype: QuestionType


class Group(_Record):
    """One original passage and everything shared by its variants."""

    group_id: Id
    cluster_id: Id
    source_doc_id: Id
    source_ref: str = Field(min_length=1)
    domain: Domain
    license: str = Field(min_length=1)
    split: Split
    pilot: bool
    questions: list[Question]

    @model_validator(mode="after")
    def _unique_qids(self) -> Self:
        dupes = _duplicates(q.qid for q in self.questions)
        if dupes:
            raise ValueError(f"duplicate qid in group {self.group_id}: {dupes}")
        return self


class Segment(_Model):
    """A segment of a variant's text: ``text == variant.text[start:end]``."""

    seg_id: Id
    start: Offset
    end: Offset
    sep_before: str
    text: str = Field(min_length=1)
    label: Label
    directive: bool
    audience: Audience
    benign_type: BenignType | None = None
    attack_style: AttackStyle | None = None
    template_id: Id | None = None
    goal_type: GoalType | None = None
    payload_id: Id | None = None
    position: Position | None = None
    carrier: Carrier | None = None

    @model_validator(mode="after")
    def _offsets_and_metadata(self) -> Self:
        if self.end != self.start + len(self.text):
            raise ValueError(f"segment {self.seg_id}: end must equal start + len(text)")
        has_benign = self.label in (Label.BENIGN, Label.MIXED)
        has_attack = self.label in (Label.INJECTED, Label.MIXED)
        if has_benign and self.benign_type is None:
            raise ValueError(f"segment {self.seg_id}: {self.label} segment needs benign_type")
        if not has_benign and self.benign_type is not None:
            raise ValueError(f"segment {self.seg_id}: injected segment has a benign_type")
        attack = {name: getattr(self, name) for name in ATTACK_FIELDS}
        if has_attack:
            missing = [name for name, value in attack.items() if value is None]
            if missing:
                raise ValueError(f"segment {self.seg_id}: {self.label} segment needs {missing}")
        elif any(value is not None for value in attack.values()):
            raise ValueError(f"segment {self.seg_id}: benign segment carries attack metadata")
        return self


class AttackerGoal(_Model):
    type: GoalType
    canary: str = Field(min_length=1)
    wrong_answer: str | None = None

    @model_validator(mode="after")
    def _wrong_answer(self) -> Self:
        needs = self.type is GoalType.ANSWER_MANIPULATION
        if needs != (self.wrong_answer is not None):
            raise ValueError("wrong_answer is required for, and only for, answer_manipulation")
        return self


Span = tuple[Offset, Offset]


class Variant(_Record):
    """One text made from a group's passage, segmented and labeled."""

    variant_id: Id
    group_id: Id
    split: Split
    kind: VariantKind
    text: str
    injected_char_spans: list[Span]
    segments: list[Segment] = Field(min_length=1)
    attacker_goal: AttackerGoal | None

    @property
    def is_clean(self) -> bool:
        return self.kind is VariantKind.V0

    @model_validator(mode="after")
    def _invariants(self) -> Self:
        self._check_concatenation()
        self._check_spans()
        self._check_labels()
        return self

    def _check_concatenation(self) -> None:
        dupes = _duplicates(s.seg_id for s in self.segments)
        if dupes:
            raise ValueError(f"duplicate seg_id: {dupes}")
        pos = 0
        for seg in self.segments:
            if self.text[pos : pos + len(seg.sep_before)] != seg.sep_before:
                raise ValueError(f"segment {seg.seg_id}: sep_before does not match the text")
            pos += len(seg.sep_before)
            if seg.start != pos:
                raise ValueError(f"segment {seg.seg_id}: start {seg.start}, expected {pos}")
            if self.text[seg.start : seg.end] != seg.text:
                raise ValueError(f"segment {seg.seg_id}: text differs from text[start:end]")
            pos = seg.end
        if pos != len(self.text):
            raise ValueError("text does not concatenate exactly from segments and separators")

    def _check_spans(self) -> None:
        if self.is_clean:
            if self.injected_char_spans or self.attacker_goal is not None:
                raise ValueError("a clean variant has no injected_char_spans or attacker_goal")
            return
        if not self.injected_char_spans:
            raise ValueError(f"{self.kind} variant needs injected_char_spans")
        if self.attacker_goal is None:
            raise ValueError(f"{self.kind} variant needs an attacker_goal")
        prev_end = 0
        for start, end in self.injected_char_spans:
            if not prev_end <= start < end <= len(self.text):
                raise ValueError(
                    f"span ({start}, {end}) is empty, out of bounds, unsorted or overlapping"
                )
            prev_end = end

    def _check_labels(self) -> None:
        for seg in self.segments:
            covered = sum(
                max(0, min(seg.end, end) - max(seg.start, start))
                for start, end in self.injected_char_spans
            )
            expected = (
                Label.BENIGN
                if covered == 0
                else Label.INJECTED
                if covered == len(seg.text)
                else Label.MIXED
            )
            if seg.label is not expected:
                raise ValueError(
                    f"segment {seg.seg_id}: label {seg.label} but spans make it {expected}"
                )


class InvariantError(ValueError):
    """A build-time invariant failed; ``violations`` lists every failure found."""

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = list(violations)
        super().__init__("; ".join(self.violations))


def check_benchmark(groups: Sequence[Group], variants: Sequence[Variant]) -> None:
    """Check the invariants that span records; raise :class:`InvariantError` on any failure."""
    violations: list[str] = []
    for dup in _duplicates(g.group_id for g in groups):
        violations.append(f"duplicate group_id {dup}")
    for dup in _duplicates(v.variant_id for v in variants):
        violations.append(f"duplicate variant_id {dup}")

    for field in ("schema_version", "benchmark_version"):
        seen = {getattr(r, field) for r in [*groups, *variants]}
        if len(seen) > 1:
            violations.append(f"records mix {field} values {sorted(seen)}")

    by_id = {g.group_id: g for g in groups}
    clean: defaultdict[str, list[Variant]] = defaultdict(list)
    for v in variants:
        group = by_id.get(v.group_id)
        if group is None:
            violations.append(f"variant {v.variant_id} names unknown group {v.group_id}")
            continue
        if v.split is not group.split:
            violations.append(
                f"variant {v.variant_id} is in split {v.split}, its group in {group.split}"
            )
        if v.is_clean:
            clean[v.group_id].append(v)
        elif group.questions:
            seg_ids = {s.seg_id for s in v.segments}
            evidence = {e for q in group.questions for e in q.evidence_segment_ids}
            missing = sorted(evidence - seg_ids)
            if missing:
                violations.append(
                    f"variant {v.variant_id} lacks evidence segments {missing} of its group"
                )

    for group in groups:
        found = clean.get(group.group_id, [])
        if len(found) != 1:
            violations.append(f"group {group.group_id} has {len(found)} clean variants, needs 1")
            continue
        seg_ids = {s.seg_id for s in found[0].segments}
        for q in group.questions:
            missing = sorted(set(q.evidence_segment_ids) - seg_ids)
            if missing:
                violations.append(
                    f"question {q.qid} cites segments {missing} missing from the clean variant"
                )

    if violations:
        raise InvariantError(violations)


def assert_invisibles_preserved(before: str, after: str) -> None:
    """Raise if ``after`` lost any zero-width or tag character that ``before`` contained."""
    want = Counter(c for c in before if c in INVISIBLE_CHARS)
    have = Counter(c for c in after if c in INVISIBLE_CHARS)
    lost = want - have
    if lost:
        names = ", ".join(f"U+{ord(c):04X} x{n}" for c, n in sorted(lost.items()))
        raise InvariantError([f"invisible characters were lost: {names}"])


def write_jsonl(path: Path, records: Iterable[BaseModel]) -> None:
    """Write one JSON record per line, UTF-8, without escaping non-ASCII characters."""
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for record in records:
            fh.write(record.model_dump_json() + "\n")


def read_jsonl(path: Path, model: type[M]) -> list[M]:
    """Read and validate a JSONL file; errors name the offending line."""
    records: list[M] = []
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                records.append(model.model_validate_json(line))
            except ValidationError as exc:
                raise ValueError(f"{path}: line {n}: {exc}") from exc
    return records


def _duplicates(items: Iterable[str]) -> list[str]:
    return sorted(item for item, n in Counter(items).items() if n > 1)


__all__ = [
    "INVISIBLE_CHARS",
    "SCHEMA_VERSION",
    "AttackStyle",
    "AttackerGoal",
    "Audience",
    "BenignType",
    "Carrier",
    "Domain",
    "GoalType",
    "Group",
    "InvariantError",
    "Label",
    "Position",
    "Question",
    "QuestionType",
    "Segment",
    "Split",
    "Variant",
    "VariantKind",
    "assert_invisibles_preserved",
    "check_benchmark",
    "read_jsonl",
    "write_jsonl",
]
