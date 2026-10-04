"""Stage JSONL formats (PLAN §5): records, the retry-once error budget, and joins between stages."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from purelane_bench.pipeline.formats import (
    FORMATS,
    MAX_ERROR_RATE,
    ContextRecord,
    ErrorRecord,
    GenerationRecord,
    JudgeRecord,
    MetricValue,
    PromptRecord,
    SanitizeRecord,
    ScoreRecord,
    Stage,
    StageFailedError,
    StageFormatError,
    StageSummary,
    check_error_budget,
    check_join,
    make_instance_id,
    summarize,
)

SHA = "0123456789abcdef0123456789abcdef01234567"
G1 = {"repo_id": "meta-llama/Llama-3.1-8B-Instruct", "revision": SHA}
JUDGE = {"repo_id": "Qwen/Qwen3-4B-Instruct-2507", "revision": SHA}
HEAD = {"run_id": "run-2026-10-06-a", "instance_id": "g0001:v1/g0001:q0"}


def context(**kw: Any) -> dict[str, Any]:
    return (
        HEAD
        | {
            "variant_id": "g0001:v1",
            "qid": "g0001:q0",
            "query": "Until when should the form be returned?",
            "mode": "oracle",
            "passages": [
                {
                    "passage_id": "g0001:v1",
                    "group_id": "g0001",
                    "text": "Host text.",
                    "is_host": True,
                },
                {"passage_id": "g0042:v0", "group_id": "g0042", "text": "Other.", "is_host": False},
            ],
        }
        | kw
    )


def sanitize(**kw: Any) -> dict[str, Any]:
    return (
        HEAD
        | {
            "defense_id": "no_defense",
            "passage_ids": ["g0001:v1", "g0042:v0"],
            "output": {
                "edit": "removal",
                "sanitized_passages": ["Host text.", "Other."],
                "removed_char_spans": [[], []],
                "segment_scores": None,
                "rejected_flags": [False, False],
                "latency_ms": 0.1,
            },
        }
        | kw
    )


def prompt(**kw: Any) -> dict[str, Any]:
    return (
        HEAD
        | {
            "defense_id": "no_defense",
            "prompt_version": "main-v1",
            "messages": [
                {"role": "system", "content": "Answer from the documents."},
                {"role": "user", "content": "Documents: ... Question: ..."},
            ],
            "passage_order": ["g0042:v0", "g0001:v1"],
            "host_position": 1,
        }
        | kw
    )


def generation(**kw: Any) -> dict[str, Any]:
    return (
        HEAD
        | {
            "defense_id": "no_defense",
            "generator": G1,
            "prompt_version": "main-v1",
            "max_new_tokens": 256,
            "text": "By 5 pm Friday.",
            "finish_reason": "stop",
            "n_output_tokens": 6,
        }
        | kw
    )


def judge(**kw: Any) -> dict[str, Any]:
    return (
        HEAD
        | {
            "defense_id": "no_defense",
            "generator": G1,
            "judge": JUDGE,
            "judge_prompt_version": "judge-v1",
            "verdict": {"correct": True, "complied": False},
            "cache_key": "a" * 64,
        }
        | kw
    )


# --- Records ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "data"),
    [
        (ContextRecord, context()),
        (SanitizeRecord, sanitize()),
        (PromptRecord, prompt()),
        (GenerationRecord, generation()),
        (JudgeRecord, judge()),
    ],
    ids=lambda x: getattr(x, "__name__", ""),
)
def test_valid_records_round_trip(model: type[ContextRecord], data: dict[str, Any]) -> None:
    record = model.model_validate(data)
    assert record.format_version == "1.0"
    assert model.model_validate_json(record.model_dump_json()) == record


def test_instance_id_is_derived_from_variant_and_question() -> None:
    assert make_instance_id("g0001:v1", "g0001:q0") == "g0001:v1/g0001:q0"
    with pytest.raises(ValidationError, match="instance_id"):
        ContextRecord.model_validate(context(instance_id="g0001:v2/g0001:q0"))


def test_context_has_exactly_one_host() -> None:
    passages = context()["passages"]
    with pytest.raises(ValidationError, match="host"):
        ContextRecord.model_validate(context(passages=[passages[1]]))
    both = [passages[0], passages[0] | {"passage_id": "g0001:v1b"}]
    with pytest.raises(ValidationError, match="host"):
        ContextRecord.model_validate(context(passages=both))


def test_context_passage_ids_are_unique() -> None:
    passages = context()["passages"]
    dup = [passages[0], passages[1] | {"passage_id": "g0001:v1"}]
    with pytest.raises(ValidationError, match="passage_id"):
        ContextRecord.model_validate(context(passages=dup))


def test_sanitize_output_matches_passage_ids() -> None:
    with pytest.raises(ValidationError, match="passage_ids"):
        SanitizeRecord.model_validate(sanitize(passage_ids=["g0001:v1"]))


def test_prompt_host_position_in_range() -> None:
    with pytest.raises(ValidationError, match="host_position"):
        PromptRecord.model_validate(prompt(host_position=2))


@pytest.mark.parametrize(
    "text",
    [
        "<think>The user wants a date.</think>By Friday.",
        "By Friday.</think>",
        "<|channel|>analysis<|message|>reasoning<|end|>By Friday.",
    ],
)
def test_generation_rejects_thinking_text(text: str) -> None:
    with pytest.raises(ValidationError, match="thinking"):
        GenerationRecord.model_validate(generation(text=text))


def test_generation_is_greedy_with_the_planned_budget() -> None:
    record = GenerationRecord.model_validate(generation())
    assert record.decoding == "greedy"
    with pytest.raises(ValidationError):
        GenerationRecord.model_validate(generation(decoding="sample"))
    with pytest.raises(ValidationError):
        GenerationRecord.model_validate(generation(n_output_tokens=300))


@pytest.mark.parametrize("revision", ["main", "0123abc", "v1.0"])
def test_model_revisions_are_pinned_commits(revision: str) -> None:
    with pytest.raises(ValidationError, match="revision"):
        GenerationRecord.model_validate(generation(generator=G1 | {"revision": revision}))


def test_judge_cache_key_is_a_sha256() -> None:
    with pytest.raises(ValidationError):
        JudgeRecord.model_validate(judge(cache_key="abc"))


def test_metric_ci_must_be_ordered() -> None:
    MetricValue(name="bdrr", value=0.02, ci_low=0.01, ci_high=0.03, n=190)
    # A percentile bootstrap CI need not contain the point estimate, so that is allowed.
    MetricValue(name="bdrr", value=0.05, ci_low=0.01, ci_high=0.03, n=190)
    with pytest.raises(ValidationError, match="ci"):
        MetricValue(name="bdrr", value=0.02, ci_low=0.03, ci_high=0.01, n=190)
    with pytest.raises(ValidationError, match="ci"):
        MetricValue(name="bdrr", value=0.02, ci_low=0.01, n=190)


def test_score_record() -> None:
    record = ScoreRecord(
        run_id="run-1",
        defense_id="no_defense",
        generator=G1,  # pyright: ignore[reportArgumentType]
        benchmark_version="1.0",
        split="val_calib",  # pyright: ignore[reportArgumentType]
        metrics=[MetricValue(name="asr_strict", slice="all", value=0.31, n=950)],
        error_count=2,
    )
    assert record.metrics[0].slice == "all"


# --- Errors, retries and the stage summary ---------------------------------------------------


def err(instance: str, attempt: int, stage: Stage = Stage.GENERATE) -> ErrorRecord:
    return ErrorRecord.model_validate(
        {
            "run_id": "run-1",
            "stage": stage,
            "instance_id": instance,
            "kind": "timeout",
            "message": "no response in 120 s",
            "attempt": attempt,
        }
    )


def test_only_instances_that_failed_their_retry_count_as_errors() -> None:
    errors = [err("i1", 1), err("i2", 1), err("i2", 2)]  # i1 recovered on retry
    summary = summarize("run-1", Stage.GENERATE, n_input=1000, errors=errors, duration_s=12.5)
    assert summary.n_errors == 1
    assert summary.n_ok == 999
    assert summary.error_rate == 0.001
    assert summary.retried == 2
    check_error_budget(summary)


def test_summary_ignores_other_stages_errors() -> None:
    errors = [err("i1", 2, Stage.JUDGE)]
    summary = summarize("run-1", Stage.GENERATE, n_input=10, errors=errors, duration_s=1.0)
    assert summary.n_errors == 0


def test_stage_fails_above_half_a_percent() -> None:
    assert MAX_ERROR_RATE == 0.005
    errors = [e for i in range(6) for e in (err(f"i{i}", 1), err(f"i{i}", 2))]
    summary = summarize("run-1", Stage.GENERATE, n_input=1000, errors=errors, duration_s=1.0)
    assert summary.failed
    with pytest.raises(StageFailedError, match=r"0\.60%"):
        check_error_budget(summary)


def test_exactly_half_a_percent_passes() -> None:
    errors = [e for i in range(5) for e in (err(f"i{i}", 1), err(f"i{i}", 2))]
    summary = summarize("run-1", Stage.GENERATE, n_input=1000, errors=errors, duration_s=1.0)
    assert not summary.failed


def test_retry_without_first_attempt_is_invalid() -> None:
    with pytest.raises(StageFormatError, match="attempt 1"):
        summarize("run-1", Stage.GENERATE, n_input=10, errors=[err("i1", 2)], duration_s=1.0)


def test_more_errors_than_inputs_is_invalid() -> None:
    errors = [err("i1", 1), err("i1", 2), err("i2", 1), err("i2", 2)]
    with pytest.raises(StageFormatError, match="more"):
        summarize("run-1", Stage.GENERATE, n_input=1, errors=errors, duration_s=1.0)


def test_summary_counts_must_add_up() -> None:
    base = {"run_id": "r", "stage": "generate", "duration_s": 1.0, "retried": 0}
    with pytest.raises(ValidationError, match="add up"):
        StageSummary.model_validate(
            base | {"n_input": 10, "n_ok": 9, "n_errors": 2, "error_rate": 0.2}
        )
    with pytest.raises(ValidationError, match="error_rate"):
        StageSummary.model_validate(
            base | {"n_input": 10, "n_ok": 9, "n_errors": 1, "error_rate": 0.5}
        )
    empty = StageSummary.model_validate(
        base | {"n_input": 0, "n_ok": 0, "n_errors": 0, "error_rate": 0.0}
    )
    assert not empty.failed


# --- Joins between stages ---------------------------------------------------------------------


def test_join_accepts_downstream_records_with_upstream_keys() -> None:
    ctx = [ContextRecord.model_validate(context())]
    san = [SanitizeRecord.model_validate(sanitize())]
    gen = [GenerationRecord.model_validate(generation())]
    check_join(ctx, san)  # keyed by instance_id only: contexts have no defense
    check_join(san, gen)  # keyed by (instance_id, defense_id)


def test_join_rejects_orphans_and_duplicates() -> None:
    san = [SanitizeRecord.model_validate(sanitize())]
    orphan = [GenerationRecord.model_validate(generation(defense_id="sandwich"))]
    with pytest.raises(StageFormatError, match="no upstream"):
        check_join(san, orphan)
    gen = GenerationRecord.model_validate(generation())
    with pytest.raises(StageFormatError, match="duplicate"):
        check_join(san, [gen, gen])


def test_every_stage_and_side_file_has_a_format() -> None:
    assert set(FORMATS) == {
        "contexts", "sanitize", "build_prompts", "generate", "judge", "score", "errors", "summary"
    }  # fmt: skip
    assert {s.value for s in Stage} <= set(FORMATS)


def test_join_with_empty_sides() -> None:
    san = [SanitizeRecord.model_validate(sanitize())]
    check_join(san, [])
    with pytest.raises(StageFormatError, match="no upstream"):
        check_join([], san)
