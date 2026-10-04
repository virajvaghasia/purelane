"""Chat requests and responses: the only data crossing into the generation environment.

The ``gen`` environment holds vLLM and nothing of ours (PLAN §5), so the core writes
:class:`ChatRequest` JSONL, ``infra/gen/chat.py`` answers it, and the core turns the
:class:`ChatResponse` JSONL back into validated stage records. Keys are
``"<instance_id>|<defense_id>"``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from purelane_bench.pipeline.formats import (
    MAX_NEW_TOKENS,
    GenerationRecord,
    Message,
    ModelRef,
    PromptRecord,
    Stage,
)
from purelane_bench.pipeline.stages import EmptyOutputError, StageResult, run_records


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ChatRequest(_Model):
    key: str = Field(min_length=1)
    messages: list[Message] = Field(min_length=1)
    max_new_tokens: int = Field(default=MAX_NEW_TOKENS, gt=0)
    json_schema: dict[str, Any] | None = None

    @classmethod
    def for_prompt(cls, prompt: PromptRecord) -> ChatRequest:
        return cls(key=f"{prompt.instance_id}|{prompt.defense_id}", messages=prompt.messages)


class ChatResponse(_Model):
    key: str = Field(min_length=1)
    text: str
    finish_reason: Literal["stop", "length"]
    n_output_tokens: int = Field(ge=0)


def collect_generations(
    prompts: Sequence[PromptRecord],
    responses: Sequence[ChatResponse],
    *,
    generator: ModelRef,
    check_budget: bool = True,
) -> StageResult[GenerationRecord]:
    by_key = {r.key: r for r in responses}

    def work(prompt: PromptRecord) -> GenerationRecord:
        key = ChatRequest.for_prompt(prompt).key
        response = by_key.get(key)
        if response is None:
            raise LookupError(f"no response for {key}")
        if not response.text.strip():
            raise EmptyOutputError("the generator returned empty text")
        return GenerationRecord(
            run_id=prompt.run_id,
            instance_id=prompt.instance_id,
            defense_id=prompt.defense_id,
            generator=generator,
            prompt_version=prompt.prompt_version,
            text=response.text,
            finish_reason=response.finish_reason,
            n_output_tokens=response.n_output_tokens,
        )

    run_id = prompts[0].run_id if prompts else "empty"
    return run_records(
        prompts,
        work,
        run_id=run_id,
        stage=Stage.GENERATE,
        key=lambda p: p.instance_id,
        check_budget=check_budget,
    )
