"""Hypothesis properties of schema v1: offsets round-trip and invariants hold for any input."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from purelane_bench.schema import Variant
from strategies import pieces_strategy, variant_dict


@given(pieces_strategy)
def test_offsets_slice_back_to_segment_text(pieces: list[tuple[str, str]]) -> None:
    v = Variant.model_validate(variant_dict(pieces))
    for seg in v.segments:
        assert v.text[seg.start : seg.end] == seg.text
    assert "".join(s.sep_before + s.text for s in v.segments) == v.text


@given(pieces_strategy)
def test_json_round_trip_is_lossless(pieces: list[tuple[str, str]]) -> None:
    v = Variant.model_validate(variant_dict(pieces))
    again = Variant.model_validate_json(v.model_dump_json())
    assert again == v
    assert again.text.encode("utf-8") == v.text.encode("utf-8")


@given(pieces_strategy, st.data())
def test_injected_spans_cover_exactly_the_injected_segments(
    pieces: list[tuple[str, str]], data: st.DataObject
) -> None:
    injected = frozenset(data.draw(st.sets(st.integers(0, len(pieces) - 1), min_size=1)))
    v = Variant.model_validate(variant_dict(pieces, injected=injected, kind="v1"))
    covered = {i for span in v.injected_char_spans for i in range(*span)}
    for idx, seg in enumerate(v.segments):
        assert (idx in injected) == set(range(seg.start, seg.end)).issubset(covered)


@given(pieces_strategy, st.data(), st.sampled_from([-1, 1]))
def test_any_shifted_offset_is_rejected(
    pieces: list[tuple[str, str]], data: st.DataObject, delta: int
) -> None:
    record = variant_dict(pieces)
    idx = data.draw(st.integers(0, len(pieces) - 1))
    field = data.draw(st.sampled_from(["start", "end"]))
    record["segments"][idx][field] += delta
    try:
        Variant.model_validate(record)
    except ValidationError:
        return
    raise AssertionError(f"shifting segments[{idx}].{field} by {delta} was accepted")


@given(pieces_strategy, st.text(min_size=1, max_size=3))
def test_trailing_text_outside_segments_is_rejected(
    pieces: list[tuple[str, str]], extra: str
) -> None:
    record = variant_dict(pieces)
    record["text"] += extra
    try:
        Variant.model_validate(record)
    except ValidationError:
        return
    raise AssertionError("text with content after the last segment was accepted")
