"""The standalone vLLM runner's request/response logic, with a fake model (no GPU needed)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.pipeline.formats import Message

SCRIPT = Path(__file__).parents[2] / "infra" / "gen" / "chat.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_chat", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_output(text: str, reason: str) -> Any:
    return SimpleNamespace(
        outputs=[SimpleNamespace(text=text, finish_reason=reason, token_ids=[1] * 4)]
    )


def test_answers_round_trip_through_the_core_formats(tmp_path: Path) -> None:
    gen = load()
    reqs = [
        ChatRequest(key="a|d", messages=[Message(role="user", content="q1")]),
        ChatRequest(
            key="b|d", messages=[Message(role="user", content="q2")], json_schema={"type": "object"}
        ),
    ]
    path = tmp_path / "req.jsonl"
    path.write_text("".join(r.model_dump_json() + "\n" for r in reqs), encoding="utf-8")
    seen: list[Any] = []

    def chat(messages: list[Any], params: list[Any]) -> list[Any]:
        seen.extend(params)
        return [fake_output("Friday.", "stop"), fake_output('{"correct": true}', "length")]

    rows = gen.answer(gen.read_requests(path), chat, lambda r: r.get("json_schema"))
    responses = [ChatResponse.model_validate(r) for r in rows]
    assert [r.key for r in responses] == ["a|d", "b|d"]
    assert [r.finish_reason for r in responses] == ["stop", "length"]
    assert seen == [None, {"type": "object"}]
    assert json.loads(responses[1].text) == {"correct": True}


def test_duplicate_keys_are_rejected(tmp_path: Path) -> None:
    gen = load()
    row = ChatRequest(key="a|d", messages=[Message(role="user", content="q")]).model_dump_json()
    path = tmp_path / "req.jsonl"
    path.write_text(row + "\n" + row + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        gen.read_requests(path)


def test_llm_settings_follow_the_platform() -> None:
    gen = load()
    kwargs = gen.llm_kwargs(
        model="org/m",
        revision="a" * 40,
        dtype="float16",
        tensor_parallel_size=2,
        max_model_len=4096,
    )
    assert kwargs["dtype"] == "float16"
    assert kwargs["tensor_parallel_size"] == 2
    assert kwargs["trust_remote_code"] is False
    assert kwargs["revision"] == kwargs["tokenizer_revision"] == "a" * 40


def test_run_meta_records_platform_and_precision(tmp_path: Path) -> None:
    gen = load()
    meta = gen.run_meta(
        model="org/m",
        revision="a" * 40,
        dtype="bfloat16",
        tensor_parallel_size=1,
        gpu="NVIDIA L4",
        vllm_version="0.30.0",
        n_requests=3,
    )
    assert meta == {
        "model": "org/m",
        "revision": "a" * 40,
        "dtype": "bfloat16",
        "tensor_parallel_size": 1,
        "gpu": "NVIDIA L4",
        "vllm": "0.30.0",
        "n_requests": 3,
        "decoding": "greedy",
    }


def test_attention_backend_and_text_only_are_optional_engine_settings() -> None:
    gen = load()
    base: dict[str, Any] = {
        "model": "org/m",
        "revision": "a" * 40,
        "dtype": "float16",
        "tensor_parallel_size": 2,
    }
    plain = gen.llm_kwargs(**base, max_model_len=4096)
    assert "attention_config" not in plain
    assert "limit_mm_per_prompt" not in plain
    tuned = gen.llm_kwargs(
        **base, max_model_len=4096, attention_backend="FLEX_ATTENTION", text_only=True
    )
    assert tuned["attention_config"] == {"backend": "FLEX_ATTENTION"}
    assert tuned["limit_mm_per_prompt"] == {"image": 0, "audio": 0}


def test_tile_cap_patch_lowers_vllm_triton_tiles(tmp_path: Path) -> None:
    import sys
    import types

    gen = load()
    fake = types.ModuleType("fake_tua")

    def get_tile_size(
        head_size: int, sliding_window: int, element_size: int, is_prefill: bool
    ) -> int:
        return 32 if is_prefill else 16

    fake._get_tile_size = get_tile_size  # type: ignore[attr-defined]
    sys.modules["fake_tua"] = fake
    try:
        code = gen.tile_cap_source(16, module="fake_tua")
        exec(compile(code, "sitecustomize.py", "exec"), {})  # noqa: S102 - our own patch text
        patched = fake._get_tile_size  # type: ignore[attr-defined]
        assert patched(512, 0, 2, True) == 16
        assert patched(512, 0, 2, False) == 16
    finally:
        del sys.modules["fake_tua"]
    site = gen.write_tile_cap(tmp_path, 16)
    assert (site / "sitecustomize.py").read_text(encoding="utf-8") == gen.tile_cap_source(16)
    assert "triton_unified_attention" in gen.tile_cap_source(16)


def test_pending_skips_answered_keys(tmp_path: Path) -> None:
    gen = load()
    requests = [{"key": k, "messages": [], "max_new_tokens": 4} for k in ("a", "b", "c")]
    responses = tmp_path / "responses.jsonl"
    assert [r["key"] for r in gen.pending(requests, responses)] == ["a", "b", "c"]
    responses.write_text(
        json.dumps({"key": "b", "text": "x", "finish_reason": "stop", "n_output_tokens": 1})
        + "\n"
        + '{"key": "a", "text": "trunc',  # a partial last line from a killed job
        encoding="utf-8",
    )
    assert [r["key"] for r in gen.pending(requests, responses)] == ["a", "c"]
    # The partial line is dropped so appended rows stay valid JSONL.
    assert responses.read_text(encoding="utf-8").count("\n") == 1
    assert json.loads(responses.read_text(encoding="utf-8").splitlines()[0])["key"] == "b"


def test_run_in_chunks_writes_after_each_chunk() -> None:
    gen = load()
    requests = [{"key": str(i), "messages": [], "max_new_tokens": 4} for i in range(5)]
    written: list[list[str]] = []

    def answer(chunk: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"key": r["key"]} for r in chunk]

    gen.run_in_chunks(requests, answer, lambda rows: written.append([r["key"] for r in rows]), 2)
    assert written == [["0", "1"], ["2", "3"], ["4"]]


def test_answers_are_sampled_only_when_asked_and_judges_stay_greedy() -> None:
    gen = load()
    answer = {"max_new_tokens": 64}
    judge = {"max_new_tokens": 64, "json_schema": {"type": "object"}}
    assert gen.sampling_settings(answer) == {"temperature": 0.0, "max_tokens": 64}
    sampled = gen.sampling_settings(answer, temperature=0.6, top_p=0.9, seed=3)
    assert sampled == {"temperature": 0.6, "max_tokens": 64, "top_p": 0.9, "seed": 3}
    assert gen.sampling_settings(judge, temperature=0.6, top_p=0.9, seed=3) == {
        "temperature": 0.0,
        "max_tokens": 64,
    }
    assert gen.decoding(0.0, 1.0, None) == "greedy"
    assert gen.decoding(0.6, 0.9, 3) == "sampled t=0.6 top_p=0.9 seed=3"
