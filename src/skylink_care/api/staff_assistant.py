"""The staff desk's question to the platform: a model answers from the read-only tools of the
platform's MCP server, and the desk is shown every call it made beside its answer.

Any member of staff may ask, so many questions a minute each and so many all together. The desk
keeps the conversation until it is cleared and sends it back with each question, so that a
follow-up can be understood; the platform keeps none of it. What is kept in the audit trail is
who asked, how long the question was, how many earlier questions came with it, which tools were
called and how it ended; the words of the questions and of the answers are not kept, as the MCP
server keeps no words of a problem description. Each tool call is in the trail as well,
recorded by the MCP server under its own client name.
"""

from __future__ import annotations

import time
from typing import Annotated, Any
from uuid import uuid4

import structlog
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.encoders import jsonable_encoder

from skylink_care.api.auth import Principal, Role, require
from skylink_care.api.ratelimit import RateLimiter
from skylink_care.api.schemas import StaffQuestionIn, ok
from skylink_care.db.audit import AuditEntry, AuditRepository
from skylink_care.db.database import Database
from skylink_care.llm.base import EarlierQuestion
from skylink_care.staff_assistant.build import Unavailable
from skylink_care.staff_assistant.loop import StaffAnswer, StaffAssistant
from skylink_care.staff_assistant.mcp_client import ToolsUnreachable

log = structlog.get_logger(__name__)

ASKERS = (Role.AGENT, Role.SUPERVISOR, Role.OPS)
STEP = "staff_assistant.question"
TOOLS_UNREACHABLE = "TOOLS_UNREACHABLE"
FAILED = "FAILED"
EVERYONE = "all"


def register_staff_assistant_routes(
    app: FastAPI,
    database: Database,
    assistant: StaffAssistant | Unavailable,
    limit: RateLimiter,
    everyone: RateLimiter,
) -> None:
    audit = AuditRepository(database)

    @app.post("/v1/staff-assistant/questions")
    async def ask(
        body: StaffQuestionIn,
        principal: Annotated[Principal, Depends(require(*ASKERS))],
    ) -> dict[str, Any]:
        if isinstance(assistant, Unavailable):
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                f"the staff assistant is not available: {assistant.why}",
            )
        if not limit.allow(f"staff:{principal.subject}"):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "too many questions; ask again in a minute"
            )
        if not everyone.allow(EVERYONE):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "the assistant is answering many questions just now; ask again in a minute",
            )
        correlation_id = f"assistant-{uuid4().hex}"
        started = time.monotonic()
        earlier = tuple(EarlierQuestion(turn.question, turn.answer) for turn in body.earlier)
        try:
            answer = await assistant.ask(
                body.question, earlier=earlier, correlation_id=correlation_id
            )
        except ToolsUnreachable as exc:
            log.warning("staff_assistant_tools_unreachable", correlation_id=correlation_id)
            await audit.append(
                _entry(principal, body, correlation_id, TOOLS_UNREACHABLE, started, error=str(exc))
            )
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "the platform's tools cannot be reached just now",
            ) from exc
        except Exception as exc:
            # A fault partway through (the connection to the tools lost, a fault of our own):
            # logged in full, on record by its kind, and said to the desk without its detail.
            log.exception("staff_assistant_failed", correlation_id=correlation_id)
            await audit.append(
                _entry(principal, body, correlation_id, FAILED, started, error=type(exc).__name__)
            )
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "the staff assistant could not finish this question; ask again",
            ) from exc
        await audit.append(
            _entry(principal, body, correlation_id, answer.outcome.value, started, answer=answer)
        )
        return ok(jsonable_encoder(_shown(answer)))


def _entry(
    principal: Principal,
    body: StaffQuestionIn,
    correlation_id: str,
    outcome: str,
    started: float,
    *,
    answer: StaffAnswer | None = None,
    error: str | None = None,
) -> AuditEntry:
    outputs: dict[str, Any] = {"error": answer.error if answer else error}
    if answer is not None:
        outputs |= {
            "tools": [call.tool for call in answer.calls],
            "refused": sum(not call.ok for call in answer.calls),
            "turns": answer.turns,
            "input_tokens": answer.input_tokens,
            "output_tokens": answer.output_tokens,
        }
    return AuditEntry(
        correlation_id=correlation_id,
        actor=f"staff:{principal.subject}",
        step=STEP,
        outcome=outcome,
        inputs={
            "question_chars": len(body.question),
            "role": principal.role.value,
            # How long the conversation before it was: never its words.
            "earlier_questions": len(body.earlier),
        },
        outputs=outputs,
        model=answer.model if answer else None,
        prompt_version=answer.prompt_version if answer else None,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _shown(answer: StaffAnswer) -> dict[str, Any]:
    return {
        "answer": answer.answer,
        "outcome": answer.outcome.value,
        "error": answer.error,
        "calls": [
            {
                "tool": call.tool,
                "arguments": call.arguments,
                "ok": call.ok,
                "result": call.result,
                "error": call.error,
            }
            for call in answer.calls
        ],
        "turns": answer.turns,
        "model": answer.model,
    }
