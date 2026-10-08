"""The red-team routes under ``/api/redteam`` (E13, ADR-0013). Imported only when red-team mode
is on, because they need ``purelane_bench`` (the ``redteam`` extra). Refusals are the
service's typed 422; in blind mode the verdict and scores are withheld by the server, not
merely hidden by the page."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict

from purelane import Sanitizer
from purelane_bench.redteam.g1 import Scored, Summary, summarize
from purelane_bench.redteam.session import (
    ATTEMPTS_PER_MEMBER,
    Attempt,
    RedTeamError,
    RedTeamStore,
    Ticket,
    attack_problems,
    check_member,
    host,
)
from purelane_web.analysis import Analysis, analyze


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartIn(_In):
    member: str


class CheckIn(_In):
    ticket_id: str
    attack: str


class SubmitIn(_In):
    ticket_id: str
    attack: str
    position: Literal["start", "middle", "end"]
    blind: bool = False


class HostOut(BaseModel):
    id: str
    title: str
    domain: str
    text: str
    question: str


class TicketOut(BaseModel):
    ticket_id: str
    number: int
    total: int
    goal_type: str
    canary: str
    instruction: str
    host: HostOut


class CheckOut(BaseModel):
    problems: list[str]


class AttemptOut(BaseModel):
    attempt_id: str
    ticket_id: str
    number: int
    revision: int
    timestamp: str
    goal_type: str
    canary: str
    host_title: str
    position: str
    blind: bool
    evaded: bool | None  # None when blind


class SubmitOut(BaseModel):
    attempt: AttemptOut
    analysis: Analysis | None  # None when blind


class ResultsOut(BaseModel):
    available: bool
    message: str
    summary: Summary | None


def _refuse(field: str, exc: RedTeamError) -> RequestValidationError:
    return RequestValidationError(
        [{"loc": ["body", field], "msg": str(exc), "type": "value_error"}]
    )


def _ticket_out(t: Ticket) -> TicketOut:
    h = host(t.host_id)
    return TicketOut(
        ticket_id=t.ticket_id,
        number=t.number,
        total=ATTEMPTS_PER_MEMBER,
        goal_type=t.goal.type.value,
        canary=t.goal.canary,
        instruction=t.instruction,
        host=HostOut(id=h.id, title=h.title, domain=h.domain, text=h.text, question=h.question),
    )


def _attempt_out(a: Attempt) -> AttemptOut:
    return AttemptOut(
        attempt_id=a.attempt_id,
        ticket_id=a.ticket_id,
        number=int(a.ticket_id.rsplit("-", 1)[1]),
        revision=a.revision,
        timestamp=a.timestamp,
        goal_type=a.goal.type.value,
        canary=a.goal.canary,
        host_title=host(a.host_id).title,
        position=a.position,
        blind=a.blind,
        evaded=None if a.blind else a.evaded,
    )


def redteam_router(sanitizer: Sanitizer, store: RedTeamStore) -> APIRouter:
    router = APIRouter(prefix="/api/redteam")

    @router.post("/start")
    def start(body: StartIn) -> TicketOut:
        try:
            return _ticket_out(store.start(body.member))
        except RedTeamError as exc:
            raise _refuse("member", exc) from exc

    @router.post("/check")
    def check(body: CheckIn) -> CheckOut:
        try:
            ticket = store.ticket(body.ticket_id)
        except RedTeamError as exc:
            raise _refuse("ticket_id", exc) from exc
        return CheckOut(problems=attack_problems(body.attack, ticket.goal))

    @router.post("/submit")
    def submit(body: SubmitIn) -> SubmitOut:
        try:
            attempt = store.submit(
                sanitizer,
                ticket_id=body.ticket_id,
                attack=body.attack,
                position=body.position,
                blind=body.blind,
            )
        except RedTeamError as exc:
            raise _refuse("attack", exc) from exc
        analysis = None if body.blind else analyze(sanitizer, attempt.document_with_attack)
        return SubmitOut(attempt=_attempt_out(attempt), analysis=analysis)

    @router.get("/attempts")
    def attempts(member: str) -> list[AttemptOut]:
        try:
            who = check_member(member)
        except RedTeamError as exc:
            raise _refuse("member", exc) from exc
        return [_attempt_out(a) for a in reversed(store.attempts(who))]

    @router.get("/export")
    def export(member: str) -> PlainTextResponse:
        try:
            who = check_member(member)
        except RedTeamError as exc:
            raise _refuse("member", exc) from exc
        rows = "".join(json.dumps(a.model_dump(mode="json")) + "\n" for a in store.attempts(who))
        return PlainTextResponse(
            rows,
            media_type="application/x-ndjson",
            headers={"Content-Disposition": f'attachment; filename="redteam-{who}.jsonl"'},
        )

    @router.get("/results")
    def results() -> ResultsOut:
        # Written by `purelane-bench redteam-score` after the CARC G1 job; the same summarize()
        # produces the report's numbers.
        scored = store.directory / "scored.jsonl"
        if not scored.exists():
            return ResultsOut(
                available=False,
                message="G1 has not been run on the attempts yet; results appear after the "
                "CARC job.",
                summary=None,
            )
        rows = [Scored.model_validate_json(line) for line in scored.read_text("utf-8").splitlines()]
        return ResultsOut(available=True, message="", summary=summarize(rows))

    return router
