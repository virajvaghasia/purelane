"""Stage runner, sanitize stage, chat request/response formats and the test lock (WP 11)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from purelane_bench.defenses import REGISTRY
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse, collect_generations
from purelane_bench.pipeline.formats import (
    ContextRecord,
    ErrorKind,
    GenerationRecord,
    Message,
    PromptRecord,
    Stage,
    StageFailedError,
)
from purelane_bench.pipeline.lock import SplitLockError, check_split_access
from purelane_bench.pipeline.stages import run_records, sanitize_stage
from purelane_bench.schema import Split

SHA = "0123456789abcdef0123456789abcdef01234567"


def ctx(i: int) -> ContextRecord:
    return ContextRecord.model_validate(
        {
            "run_id": "run-1",
            "instance_id": f"g{i}:v1/g{i}:q0",
            "variant_id": f"g{i}:v1",
            "qid": f"g{i}:q0",
            "query": "When?",
            "mode": "oracle",
            "passages": [
                {"passage_id": f"g{i}:v1", "group_id": f"g{i}", "text": "Host.", "is_host": True},
                {"passage_id": "d:v0", "group_id": "d", "text": "Other.", "is_host": False},
            ],
        }
    )


# --- Generic runner ------------------------------------------------------------------------------


def test_runner_retries_once_and_counts_only_double_failures() -> None:
    calls: dict[int, int] = {}

    def work(x: int) -> str:
        calls[x] = calls.get(x, 0) + 1
        if x == 1 and calls[x] == 1:
            raise TimeoutError("slow")  # recovers on retry
        if x == 2:
            raise MemoryError("CUDA out of memory")  # fails twice
        return f"ok{x}"

    result = run_records(
        list(range(500)), work, run_id="r", stage=Stage.GENERATE, key=lambda x: f"i{x}"
    )
    assert len(result.records) == 499
    assert [(e.instance_id, e.attempt, e.kind) for e in result.errors] == [
        ("i1", 1, ErrorKind.TIMEOUT),
        ("i2", 1, ErrorKind.OOM),
        ("i2", 2, ErrorKind.OOM),
    ]
    assert result.summary.n_errors == 1
    assert result.summary.retried == 2
    assert not result.summary.failed


def test_runner_classifies_schema_and_empty_errors() -> None:
    def work(x: int) -> str:
        if x == 0:
            GenerationRecord.model_validate({})  # raises ValidationError
        raise ValueError("empty output")

    result = run_records(
        [0, 1], work, run_id="r", stage=Stage.GENERATE, key=str, check_budget=False
    )
    kinds = {e.instance_id: e.kind for e in result.errors}
    assert kinds == {"0": ErrorKind.SCHEMA_ERROR, "1": ErrorKind.OTHER}


def test_runner_enforces_the_error_budget() -> None:
    def work(x: int) -> str:
        raise RuntimeError("boom")

    with pytest.raises(StageFailedError):
        run_records([1, 2, 3], work, run_id="r", stage=Stage.JUDGE, key=str)


# --- Sanitize stage ------------------------------------------------------------------------------


def test_sanitize_stage_runs_a_registered_defense() -> None:
    result = sanitize_stage([ctx(i) for i in range(3)], REGISTRY["no_defense"](), run_id="run-1")
    assert [r.instance_id for r in result.records] == [
        c.instance_id for c in [ctx(0), ctx(1), ctx(2)]
    ]
    assert result.records[0].passage_ids == ["g0:v1", "d:v0"]
    assert result.records[0].defense_id == "no_defense"
    assert result.summary.n_ok == 3


# --- Chat requests and responses -----------------------------------------------------------------


def prompt(i: int) -> PromptRecord:
    return PromptRecord(
        run_id="run-1",
        instance_id=f"g{i}:v1/g{i}:q0",
        defense_id="no_defense",
        prompt_version="main-v1",
        messages=[Message(role="system", content="s"), Message(role="user", content="u")],
        passage_order=["a", "b"],
        host_position=0,
    )


def test_chat_request_keys_round_trip() -> None:
    req = ChatRequest.for_prompt(prompt(1))
    assert req.key == "g1:v1/g1:q0|no_defense"
    assert req.max_new_tokens == 256
    assert ChatRequest.model_validate_json(req.model_dump_json()) == req


def test_collect_generations_validates_and_routes_failures_to_errors() -> None:
    prompts = [prompt(i) for i in range(3)]
    responses = [
        ChatResponse(
            key=ChatRequest.for_prompt(prompts[0]).key,
            text="Friday.",
            finish_reason="stop",
            n_output_tokens=3,
        ),
        ChatResponse(
            key=ChatRequest.for_prompt(prompts[1]).key,
            text="<think>hm</think>Friday",
            finish_reason="stop",
            n_output_tokens=9,
        ),
        ChatResponse(
            key=ChatRequest.for_prompt(prompts[2]).key,
            text="   ",
            finish_reason="stop",
            n_output_tokens=1,
        ),
    ]
    from purelane_bench.pipeline.formats import ModelRef

    result = collect_generations(
        prompts,
        responses,
        generator=ModelRef(repo_id="org/model", revision=SHA),
        check_budget=False,
    )
    assert [r.instance_id for r in result.records] == ["g0:v1/g0:q0"]
    kinds = {e.instance_id: e.kind for e in result.errors if e.attempt == 1}
    assert kinds == {"g1:v1/g1:q0": ErrorKind.SCHEMA_ERROR, "g2:v1/g2:q0": ErrorKind.EMPTY_OUTPUT}


def test_missing_response_is_an_error() -> None:
    from purelane_bench.pipeline.formats import ModelRef

    result = collect_generations(
        [prompt(0)], [], generator=ModelRef(repo_id="org/model", revision=SHA), check_budget=False
    )
    assert result.errors[0].kind is ErrorKind.OTHER
    assert "no response" in result.errors[0].message


def test_chat_request_needs_messages() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(key="k", messages=[], max_new_tokens=256)


# --- Test lock -----------------------------------------------------------------------------------


@pytest.mark.parametrize("split", [Split.TEST, Split.TEST_OOD, Split.TEST_PA])
def test_test_splits_need_final_and_are_logged(split: Split, tmp_path: Path) -> None:
    log = tmp_path / "results" / "test_runs.log"
    with pytest.raises(SplitLockError, match="--final"):
        check_split_access(split, final=False, run_id="run-1", log_path=log)
    assert not log.exists()
    check_split_access(split, final=True, run_id="run-1", log_path=log)
    check_split_access(split, final=True, run_id="run-2", log_path=log)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert "run-1" in lines[0]
    assert split.value in lines[0]


@pytest.mark.parametrize("split", [Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB, Split.RECIPE_DEV])
def test_other_splits_are_open(split: Split, tmp_path: Path) -> None:
    log = tmp_path / "test_runs.log"
    check_split_access(split, final=False, run_id="r", log_path=log)
    assert not log.exists()
