"""The staff desk's assistant: a model that answers a member of staff from the platform's tools.

The model is offered the read-only tools of the platform's MCP server and decides which to call
and with what. The calls are made here, not by the model: one is made only if it names a tool
that was offered, with arguments that are a JSON object, and the server then checks them
against the tool's declared bounds. What came back is shown to the model on its next turn, and
every call is kept for the desk to see under the answer.

A question may come with the conversation before it, as the desk keeps it: each earlier
question and the answer that was shown. Every turn is shown it, masked, to tell what a
follow-up is about ("and that node?"). It is not evidence, and the platform keeps none of it.

Everything is bounded. A question has at most ``MAX_ROUNDS`` turns in which the model may ask
for tools, and at most ``MAX_CALLS_PER_TURN`` calls of one turn are made; a call the same as one
made earlier in the question is not made again. After the last round the model is asked once
more with the tools withheld, and must answer from what it has. All questions together make at
most ``TOOL_CALLS_PER_MINUTE`` calls a minute, half of what the MCP server allows all its
clients, so that the assistant cannot use up the share of another. Each turn has the gateway's
time limit and the whole question a deadline. A model that fails, or a question that runs out
of time, ends without an answer and with the calls made so far.

Nothing here writes. The tools only read, the model's words go to the member of staff who
asked and to nobody else, and nothing of a customer is in what the tools return.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from skylink_care.api.ratelimit import RateLimiter, per_minute
from skylink_care.llm.base import (
    CallRecord,
    EarlierQuestion,
    Exchange,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from skylink_care.llm.gateway import LLMGateway
from skylink_care.staff_assistant.mcp_client import ToolBox, ToolSession, as_json

# Turns in which the model may ask for tools. One more follows, without them, for the answer.
MAX_ROUNDS = 4
MAX_CALLS_PER_TURN = 4
# What the model is shown of one result. The desk is given the whole of it.
MAX_RESULT_CHARS = 8_000
DEADLINE_SECONDS = 45.0
# All questions together, in a minute: half of the 60 the MCP server allows all its clients.
TOOL_CALLS_PER_MINUTE = 30
EVERY_QUESTION = "all"
# A tool's name as the model wrote it, kept to this length: it may name a tool that is not there.
MAX_NAME_CHARS = 64
UNFINISHED = "not finished: the question ran out of time while this call was out"


class Outcome(StrEnum):
    ANSWERED = "ANSWERED"
    # The model still asked for tools when it had to answer.
    ROUND_LIMIT = "ROUND_LIMIT"
    MODEL_FAILED = "MODEL_FAILED"
    DEADLINE = "DEADLINE"


@dataclass(frozen=True)
class CallMade:
    """One call the model asked for, as the desk is shown it. ``result`` is the tool's answer
    when it gave one; ``error`` is why there is none (a refusal, or a call that was not made)."""

    tool: str
    arguments: dict[str, Any] | None
    ok: bool
    result: dict[str, Any] | None = None
    error: str | None = None


@dataclass(frozen=True)
class StaffAnswer:
    answer: str | None
    outcome: Outcome
    calls: tuple[CallMade, ...]
    turns: int
    model: str | None
    prompt_version: str | None
    input_tokens: int
    output_tokens: int
    # Why the model gave no answer, when it gave none.
    error: str | None = None


@dataclass
class _Tally:
    """What one question has come to so far. Kept while it runs; given out frozen."""

    calls: list[CallMade] = field(default_factory=list)
    records: list[CallRecord] = field(default_factory=list)
    # Each call made, by its tool and its arguments.
    made: set[str] = field(default_factory=set)

    def ended(
        self, outcome: Outcome, *, answer: str | None = None, error: str | None = None
    ) -> StaffAnswer:
        last = self.records[-1] if self.records else None
        return StaffAnswer(
            answer=answer,
            outcome=outcome,
            calls=tuple(self.calls),
            turns=len(self.records),
            model=last.model if last else None,
            prompt_version=last.prompt_version if last else None,
            input_tokens=sum(record.input_tokens for record in self.records),
            output_tokens=sum(record.output_tokens for record in self.records),
            error=error,
        )


class StaffAssistant:
    def __init__(
        self,
        gateway: LLMGateway,
        tools: ToolBox,
        *,
        deadline_seconds: float = DEADLINE_SECONDS,
        call_limit: RateLimiter | None = None,
    ) -> None:
        if not gateway.uses_tools:
            raise ValueError("the configured model cannot be given tools")
        self._gateway = gateway
        self._tools = tools
        self._deadline_seconds = deadline_seconds
        self._call_limit = call_limit or per_minute(TOOL_CALLS_PER_MINUTE)

    async def ask(
        self,
        question: str,
        *,
        earlier: Sequence[EarlierQuestion] = (),
        correlation_id: str,
    ) -> StaffAnswer:
        """Answer one question, in the light of ``earlier``: the conversation before it, as the
        desk sends it (the platform keeps none). ``ToolsUnreachable`` when the tools cannot even
        be listed: nothing has been asked of the model then."""
        async with self._tools.session() as session:
            tally = _Tally()
            try:
                async with asyncio.timeout(self._deadline_seconds):
                    return await self._converse(
                        question, tuple(earlier), session, tally, correlation_id
                    )
            except TimeoutError:
                return tally.ended(Outcome.DEADLINE, error="deadline")

    async def _converse(
        self,
        question: str,
        earlier: tuple[EarlierQuestion, ...],
        session: ToolSession,
        tally: _Tally,
        correlation_id: str,
    ) -> StaffAnswer:
        history: list[Exchange] = []
        offered = tuple(session.offered)
        for round_number in range(MAX_ROUNDS + 1):
            tools_allowed = round_number < MAX_ROUNDS
            step = await self._gateway.staff_turn(
                question,
                history,
                offered,
                earlier=earlier,
                server_instructions=session.instructions,
                tools_allowed=tools_allowed,
                correlation_id=correlation_id,
            )
            tally.records.append(step.call)
            if step.turn is None:
                return tally.ended(Outcome.MODEL_FAILED, error=step.call.error)
            if not step.turn.calls:
                return tally.ended(Outcome.ANSWERED, answer=step.turn.text)
            if not tools_allowed:
                return tally.ended(
                    Outcome.ROUND_LIMIT,
                    answer=step.turn.text,
                    error="asked for tools after the last round",
                )
            results = [
                await self._result_of(index, call, offered, session, tally)
                for index, call in enumerate(step.turn.calls)
            ]
            history.append(Exchange(step.turn, tuple(results)))
        raise AssertionError("the last round always ends the question")  # pragma: no cover

    async def _result_of(
        self,
        index: int,
        call: ToolCall,
        offered: tuple[ToolSpec, ...],
        session: ToolSession,
        tally: _Tally,
    ) -> ToolResult:
        """Make one call, or say why it is not made. Either way the model is answered: every
        call it asked for needs an answer before it can be asked again."""
        name = call.name[:MAX_NAME_CHARS]
        refusal = _not_made(index, call, offered) or self._not_now(call, tally)
        if refusal is not None:
            tally.calls.append(CallMade(name, call.arguments, ok=False, error=refusal))
            return _error(call, refusal)
        arguments = call.arguments or {}
        tally.made.add(_key(call.name, arguments))
        try:
            outcome = await session.call(call.name, arguments)
        except asyncio.CancelledError:
            # The deadline came while the call was out. The desk is shown that it was asked.
            tally.calls.append(CallMade(name, arguments, ok=False, error=UNFINISHED))
            raise
        if not outcome.ok:
            tally.calls.append(CallMade(name, arguments, ok=False, error=outcome.text))
            return _error(call, outcome.text)
        tally.calls.append(CallMade(name, arguments, ok=True, result=outcome.data))
        shown = as_json(outcome.data) if outcome.data is not None else outcome.text
        return ToolResult(call.call_id, _cut(shown))

    def _not_now(self, call: ToolCall, tally: _Tally) -> str | None:
        """Why a call that may be made is not made now. Asked last: the budget is spent only
        on a call that is then made."""
        if _key(call.name, call.arguments or {}) in tally.made:
            return "not run: the same call was made earlier in this question; its answer is above."
        if not self._call_limit.allow(EVERY_QUESTION):
            return (
                "not run: the assistant has made as many tool calls as it may this minute."
                " Answer from what you have."
            )
        return None


def _not_made(index: int, call: ToolCall, offered: tuple[ToolSpec, ...]) -> str | None:
    if index >= MAX_CALLS_PER_TURN:
        return (
            f"not run: at most {MAX_CALLS_PER_TURN} tools are run in one turn."
            " Ask again for what is still needed."
        )
    if call.name not in {tool.name for tool in offered}:
        return f"not run: {call.name!r} is not offered."
    if call.arguments is None:
        return "not run: the arguments must be a JSON object."
    return None


def _key(name: str, arguments: dict[str, Any]) -> str:
    return f"{name}:{json.dumps(arguments, sort_keys=True, ensure_ascii=False)}"


def _error(call: ToolCall, why: str) -> ToolResult:
    return ToolResult(call.call_id, json.dumps({"error": why}, ensure_ascii=False), is_error=True)


def _cut(text: str) -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    rest = len(text) - MAX_RESULT_CHARS
    return f"{text[:MAX_RESULT_CHARS]} [cut: {rest} more characters were not shown]"
