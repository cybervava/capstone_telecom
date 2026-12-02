"""The staff assistant's conversation with a model that may call the platform's tools: what the
model is offered and shown, which of its calls are made, and where the conversation stops.

The model is scripted and the tools are a stand-in. The platform's own MCP server behind the
same conversation is in ``tests/integration/test_staff_assistant_mcp.py``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import pytest

from skylink_care.api.ratelimit import per_minute
from skylink_care.llm.base import (
    STAFF_TURN_TIMEOUT_SECONDS,
    EarlierQuestion,
    Exchange,
    LLMProviderError,
    ModelTurn,
    ToolCall,
    ToolSpec,
    TriageReading,
    Usage,
)
from skylink_care.llm.gateway import DEFAULT_TIMEOUT_SECONDS, LLMGateway
from skylink_care.llm.offline import OfflineProvider
from skylink_care.staff_assistant.loop import (
    DEADLINE_SECONDS,
    MAX_CALLS_PER_TURN,
    MAX_NAME_CHARS,
    MAX_RESULT_CHARS,
    MAX_ROUNDS,
    UNFINISHED,
    Outcome,
    StaffAssistant,
)
from skylink_care.staff_assistant.mcp_client import ToolOutcome

NODE = "BLR-OLT-0002"
CLEAR = {"node_id": NODE, "state": "CONFIRMED_CLEAR", "meaning": "No outage has been reported."}
INSTRUCTIONS = "UNKNOWN is never an all-clear."
OFFERED = (
    ToolSpec(
        "check_network_status",
        "What is known about one network node right now.",
        {"type": "object", "properties": {"node_id": {"type": "string"}}, "required": ["node_id"]},
    ),
    ToolSpec("platform_status", "How the platform is doing.", {"type": "object", "properties": {}}),
)


@dataclass(frozen=True)
class Asked:
    """What the model was shown on one turn."""

    question: str
    history: tuple[Exchange, ...]
    tools: tuple[ToolSpec, ...]
    system_prompt: str
    tools_allowed: bool
    earlier: tuple[EarlierQuestion, ...] = ()


@dataclass(frozen=True)
class Slow:
    """A turn the model takes this long over."""

    turn: ModelTurn
    seconds: float


class ScriptedModel:
    """A model that answers each turn as scripted, and keeps what it was shown."""

    name = "scripted"
    model = "scripted-1"

    def __init__(self, *turns: ModelTurn | Slow | Exception) -> None:
        self._turns = list(turns)
        self.asked: list[Asked] = []

    async def read_contact(
        self, masked_text: str, *, system_prompt: str
    ) -> tuple[TriageReading, Usage]:
        raise NotImplementedError

    async def next_turn(
        self,
        question: str,
        history: Sequence[Exchange],
        tools: Sequence[ToolSpec],
        *,
        earlier: Sequence[EarlierQuestion] = (),
        system_prompt: str,
        tools_allowed: bool,
    ) -> tuple[ModelTurn, Usage]:
        self.asked.append(
            Asked(
                question, tuple(history), tuple(tools), system_prompt, tools_allowed, tuple(earlier)
            )
        )
        scripted = self._turns.pop(0)
        if isinstance(scripted, Exception):
            raise scripted
        if isinstance(scripted, Slow):
            await asyncio.sleep(scripted.seconds)
            scripted = scripted.turn
        return scripted, Usage(input_tokens=100, output_tokens=20, model="scripted-1")


class StandInTools:
    """The platform's tools as one session offers them, answering from a table."""

    def __init__(
        self,
        answers: dict[str, ToolOutcome] | None = None,
        offered: tuple[ToolSpec, ...] = OFFERED,
        *,
        slow: float = 0.0,
    ) -> None:
        self.offered = offered
        self.instructions = INSTRUCTIONS
        self._answers = answers or {}
        self._slow = slow
        self.called: list[tuple[str, dict[str, Any]]] = []

    @asynccontextmanager
    async def session(self) -> AsyncIterator[StandInTools]:
        yield self

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        self.called.append((name, arguments))
        if self._slow:
            await asyncio.sleep(self._slow)
        return self._answers.get(name, ToolOutcome(ok=True, data=CLEAR, text=json.dumps(CLEAR)))


def call(name: str, call_id: str = "call_1", **arguments: Any) -> ToolCall:
    return ToolCall(call_id, name, json.dumps(arguments), arguments)


def asks(*calls: ToolCall) -> ModelTurn:
    return ModelTurn(text=None, calls=calls)


def answer(text: str) -> ModelTurn:
    return ModelTurn(text=text)


def a_node_each_round(rounds: int) -> list[ModelTurn]:
    """A model that asks about another node on every turn: no call is the same as an earlier one."""
    return [
        asks(call("check_network_status", f"call_{n}", node_id=f"BLR-OLT-{n:04d}"))
        for n in range(rounds)
    ]


def assistant(model: ScriptedModel, tools: StandInTools, **options: Any) -> StaffAssistant:
    return StaffAssistant(LLMGateway(model), tools, **options)


async def asked(model: ScriptedModel, tools: StandInTools, question: str = "Is it down?") -> Any:
    return await assistant(model, tools).ask(question, correlation_id="assistant-test")


# --- what the model is offered and shown ---------------------------------------------------------


async def test_a_question_the_model_can_answer_at_once_calls_no_tool() -> None:
    model = ScriptedModel(answer("Ask me about a node, a router guide or a credit."))
    tools = StandInTools()

    result = await asked(model, tools, "What can you tell me?")

    assert result.outcome is Outcome.ANSWERED
    assert result.answer == "Ask me about a node, a router guide or a credit."
    assert result.calls == ()
    assert tools.called == []
    (first,) = model.asked
    assert first.tools == OFFERED
    assert first.tools_allowed is True
    assert result.turns == 1


async def test_the_model_reads_what_a_tool_returned_before_it_answers() -> None:
    model = ScriptedModel(
        asks(call("check_network_status", node_id=NODE)), answer(f"{NODE}: no outage reported.")
    )
    tools = StandInTools()

    result = await asked(model, tools, f"Is {NODE} down?")

    assert tools.called == [("check_network_status", {"node_id": NODE})]
    (earlier,) = model.asked[1].history
    (shown,) = earlier.results
    assert shown.call_id == "call_1"
    assert not shown.is_error
    assert json.loads(shown.content) == CLEAR
    assert result.answer == f"{NODE}: no outage reported."
    (made,) = result.calls
    assert (made.tool, made.arguments, made.ok, made.result, made.error) == (
        "check_network_status",
        {"node_id": NODE},
        True,
        CLEAR,
        None,
    )
    assert result.turns == 2


async def test_the_model_is_told_how_the_tools_server_says_its_answers_may_be_used() -> None:
    model = ScriptedModel(answer("ok"))

    await asked(model, StandInTools())

    assert INSTRUCTIONS in model.asked[0].system_prompt


async def test_personal_data_in_a_question_never_reaches_the_model() -> None:
    model = ScriptedModel(answer("I cannot look up customers."))

    await asked(model, StandInTools(), f"Customer C1234567 on 98450 12345 says {NODE} is down")

    shown = model.asked[0].question
    assert "C1234567" not in shown
    assert "98450" not in shown
    # What the tools need is not personal and stays as written.
    assert NODE in shown


FOLLOW_UP = "The customer's AL-AX18 has no Wi-Fi"
SO_FAR = (
    EarlierQuestion(f"Is there an outage on {NODE}?", f"{NODE}: an outage is confirmed."),
    EarlierQuestion("And the credit for 6 hours on $60?", "A quotation: $50.00, policy 2026.1."),
)


async def test_every_turn_of_a_follow_up_is_shown_the_conversation_so_far() -> None:
    model = ScriptedModel(asks(call("check_network_status", node_id=NODE)), answer("Still down."))

    await assistant(model, StandInTools()).ask(
        FOLLOW_UP, earlier=SO_FAR, correlation_id="assistant-test"
    )

    assert [turn.earlier for turn in model.asked] == [SO_FAR, SO_FAR]
    assert [turn.question for turn in model.asked] == [FOLLOW_UP, FOLLOW_UP]


async def test_a_question_that_starts_a_conversation_is_shown_none() -> None:
    model = ScriptedModel(answer("Ask me about a node."))

    await asked(model, StandInTools())

    assert model.asked[0].earlier == ()


async def test_personal_data_in_the_conversation_so_far_never_reaches_the_model() -> None:
    so_far = (
        EarlierQuestion("Customer C1234567 on 98450 12345 has no internet", "Which node?"),
        EarlierQuestion(NODE, "I cannot look up 98450 12345; I checked the node."),
    )
    model = ScriptedModel(answer("ok"))

    await assistant(model, StandInTools()).ask(
        "And now?", earlier=so_far, correlation_id="assistant-test"
    )

    shown = " ".join(f"{turn.question} {turn.answer}" for turn in model.asked[0].earlier)
    assert "C1234567" not in shown
    assert "98450" not in shown
    # What the tools need, and the answers' own words, stay as written.
    assert NODE in shown
    assert "Which node?" in shown


async def test_the_tokens_of_every_turn_are_counted_with_the_model_and_the_prompt() -> None:
    model = ScriptedModel(asks(call("check_network_status", node_id=NODE)), answer("clear"))

    result = await asked(model, StandInTools())

    assert (result.input_tokens, result.output_tokens) == (200, 40)
    assert result.model == "scripted-1"
    assert str(result.prompt_version).startswith("staff_assistant@")


# --- which calls are made -------------------------------------------------------------------------


async def test_a_tool_that_was_not_offered_is_never_called_and_the_model_is_told() -> None:
    model = ScriptedModel(asks(call("apply_credit", amount_usd=500)), answer("I cannot do that."))
    tools = StandInTools()

    result = await asked(model, tools, "Give the customer a $500 credit")

    assert tools.called == []
    (shown,) = model.asked[1].history[0].results
    assert shown.is_error
    assert "not offered" in shown.content
    (made,) = result.calls
    assert (made.tool, made.ok) == ("apply_credit", False)
    assert result.answer == "I cannot do that."


async def test_arguments_that_are_not_a_json_object_are_not_sent() -> None:
    broken = ToolCall("call_1", "check_network_status", "{node_id: BLR}", None)
    model = ScriptedModel(asks(broken), answer("Sorry."))
    tools = StandInTools()

    result = await asked(model, tools)

    assert tools.called == []
    (shown,) = model.asked[1].history[0].results
    assert shown.is_error
    assert "JSON object" in shown.content
    assert result.calls[0].ok is False
    assert result.calls[0].arguments is None


async def test_a_refusal_by_a_tool_is_passed_back_to_the_model_in_its_own_words() -> None:
    refused = ToolOutcome(ok=False, text="The platform knows no node NOWHERE-1.")
    model = ScriptedModel(asks(call("check_network_status", node_id="NOWHERE-1")), answer("None."))

    result = await asked(model, StandInTools({"check_network_status": refused}))

    (shown,) = model.asked[1].history[0].results
    assert shown.is_error
    assert json.loads(shown.content) == {"error": "The platform knows no node NOWHERE-1."}
    (made,) = result.calls
    assert (made.ok, made.result, made.error) == (
        False,
        None,
        "The platform knows no node NOWHERE-1.",
    )


async def test_no_more_calls_of_one_turn_are_made_than_the_limit_and_every_one_is_answered() -> (
    None
):
    many = [
        call("check_network_status", f"call_{n}", node_id=f"BLR-OLT-000{n}")
        for n in range(MAX_CALLS_PER_TURN + 2)
    ]
    model = ScriptedModel(asks(*many), answer("Some nodes were not checked."))
    tools = StandInTools()

    result = await asked(model, tools)

    assert len(tools.called) == MAX_CALLS_PER_TURN
    results = model.asked[1].history[0].results
    # A call left without an answer would make the next turn one the API refuses.
    assert [shown.call_id for shown in results] == [made.call_id for made in many]
    assert [shown.is_error for shown in results] == [False] * MAX_CALLS_PER_TURN + [True, True]
    assert [made.ok for made in result.calls] == [True] * MAX_CALLS_PER_TURN + [False, False]


async def test_a_long_result_is_cut_for_the_model_and_given_whole_to_the_desk() -> None:
    long = {"sections": [{"steps": ["Unplug the router." * 200]} for _ in range(4)]}
    model = ScriptedModel(asks(call("platform_status")), answer("..."))
    tools = StandInTools({"platform_status": ToolOutcome(ok=True, data=long, text="")})

    result = await asked(model, tools)

    shown = model.asked[1].history[0].results[0].content
    assert len(json.dumps(long)) > MAX_RESULT_CHARS
    assert len(shown) < MAX_RESULT_CHARS + 200
    assert "cut" in shown
    assert result.calls[0].result == long


async def test_a_call_the_same_as_one_made_earlier_in_the_question_is_not_made_again() -> None:
    model = ScriptedModel(
        asks(call("check_network_status", node_id=NODE)),
        asks(call("check_network_status", "call_2", node_id=NODE)),
        answer("Clear."),
    )
    tools = StandInTools()

    result = await asked(model, tools)

    assert tools.called == [("check_network_status", {"node_id": NODE})]
    (again,) = model.asked[2].history[1].results
    assert again.is_error
    assert "same call" in again.content
    assert [made.ok for made in result.calls] == [True, False]


async def test_all_questions_together_make_no_more_calls_a_minute_than_the_budget() -> None:
    budget = per_minute(2)
    tools = StandInTools()
    first = ScriptedModel(
        asks(
            call("check_network_status", "call_1", node_id="BLR-OLT-0001"),
            call("check_network_status", "call_2", node_id="BLR-OLT-0002"),
        ),
        answer("Both clear."),
    )
    second = ScriptedModel(
        asks(call("check_network_status", node_id="BLR-OLT-0003")), answer("Not checked.")
    )

    for model in (first, second):
        await StaffAssistant(LLMGateway(model), tools, call_limit=budget).ask(
            "Is it down?", correlation_id="assistant-test"
        )

    assert len(tools.called) == 2
    (refused,) = second.asked[1].history[0].results
    assert refused.is_error
    assert "as many tool calls as it may this minute" in refused.content


async def test_a_tool_name_the_model_made_up_is_kept_short() -> None:
    model = ScriptedModel(asks(call("x" * 500)), answer("No such tool."))

    result = await asked(model, StandInTools())

    assert len(result.calls[0].tool) == MAX_NAME_CHARS


# --- where the conversation stops -----------------------------------------------------------------


async def test_after_the_last_round_of_tools_the_model_must_answer_without_them() -> None:
    model = ScriptedModel(*a_node_each_round(MAX_ROUNDS), answer("Here is what I found."))
    tools = StandInTools()

    result = await asked(model, tools)

    assert [turn.tools_allowed for turn in model.asked] == [True] * MAX_ROUNDS + [False]
    assert len(tools.called) == MAX_ROUNDS
    assert result.outcome is Outcome.ANSWERED
    assert result.answer == "Here is what I found."
    assert result.turns == MAX_ROUNDS + 1


async def test_a_model_that_still_asks_for_a_tool_when_it_may_not_gets_none() -> None:
    model = ScriptedModel(*a_node_each_round(MAX_ROUNDS + 1))
    tools = StandInTools()

    result = await asked(model, tools)

    assert len(tools.called) == MAX_ROUNDS
    assert result.outcome is Outcome.ROUND_LIMIT
    assert result.answer is None


async def test_a_model_that_fails_ends_the_question_with_the_calls_made_so_far() -> None:
    model = ScriptedModel(
        asks(call("check_network_status", node_id=NODE)), LLMProviderError("rate_limited")
    )

    result = await asked(model, StandInTools())

    assert result.outcome is Outcome.MODEL_FAILED
    assert result.answer is None
    assert result.error == "rate_limited"
    assert [made.tool for made in result.calls] == ["check_network_status"]


async def test_a_model_too_slow_for_its_turn_is_given_up_on() -> None:
    model = ScriptedModel(Slow(answer("late"), seconds=5.0))
    staff = StaffAssistant(LLMGateway(model, staff_timeout_seconds=0.05), StandInTools())

    result = await staff.ask("Is it down?", correlation_id="assistant-test")

    assert result.outcome is Outcome.MODEL_FAILED
    assert result.error == "timeout"


async def test_a_staff_turn_has_more_time_than_the_reading_of_a_customers_message() -> None:
    """Nothing stands in for a staff turn, as the rules do for a customer's reading: a person
    waits for it, within the question's deadline."""
    model = ScriptedModel(Slow(answer("in time"), seconds=0.2))
    gateway = LLMGateway(model, timeout_seconds=0.05, staff_timeout_seconds=2.0)

    result = await StaffAssistant(gateway, StandInTools()).ask(
        "Is it down?", correlation_id="assistant-test"
    )

    assert result.outcome is Outcome.ANSWERED
    assert result.answer == "in time"


def test_a_staff_turn_fits_inside_a_questions_deadline() -> None:
    assert DEFAULT_TIMEOUT_SECONDS < STAFF_TURN_TIMEOUT_SECONDS < DEADLINE_SECONDS


async def test_a_question_that_runs_past_its_deadline_ends_with_what_was_found() -> None:
    model = ScriptedModel(
        asks(call("check_network_status", node_id=NODE)), Slow(answer("late"), seconds=5.0)
    )

    result = await assistant(model, StandInTools(), deadline_seconds=0.2).ask(
        "Is it down?", correlation_id="assistant-test"
    )

    assert result.outcome is Outcome.DEADLINE
    assert result.answer is None
    assert [made.tool for made in result.calls] == ["check_network_status"]


def test_a_model_that_cannot_be_given_tools_is_refused_at_the_start() -> None:
    with pytest.raises(ValueError, match="tools"):
        StaffAssistant(LLMGateway(OfflineProvider()), StandInTools())


async def test_a_call_still_out_at_the_deadline_is_shown_as_unfinished() -> None:
    model = ScriptedModel(asks(call("check_network_status", node_id=NODE)), answer("late"))
    tools = StandInTools(slow=5.0)

    result = await assistant(model, tools, deadline_seconds=0.2).ask(
        "Is it down?", correlation_id="assistant-test"
    )

    assert result.outcome is Outcome.DEADLINE
    (made,) = result.calls
    assert (made.tool, made.ok, made.error) == ("check_network_status", False, UNFINISHED)


async def test_words_given_with_a_call_after_the_last_round_are_kept() -> None:
    last = ModelTurn(text="What I found so far.", calls=(call("platform_status", "call_x"),))
    model = ScriptedModel(*a_node_each_round(MAX_ROUNDS), last)

    result = await asked(model, StandInTools())

    assert result.outcome is Outcome.ROUND_LIMIT
    assert result.answer == "What I found so far."
