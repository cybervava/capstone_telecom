"""The staff desk's question to the platform over the API: what comes back, what is kept, and
what is said when the assistant cannot answer. Who may ask is in ``test_role_matrix.py``.

The assistant is the real one with a scripted model and stand-in tools
(``tests/unit/staff_assistant/test_loop.py``); the platform's own tools behind it are in
``tests/integration/test_staff_assistant_mcp.py``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from skylink_care.api.app import ApiDeps, create_app
from skylink_care.api.auth import Role
from skylink_care.api.ratelimit import per_minute
from skylink_care.api.schemas import EARLIER_ANSWER_CHARS, EARLIER_CHARS, EARLIER_QUESTIONS
from skylink_care.db.database import Database
from skylink_care.llm.gateway import LLMGateway
from skylink_care.staff_assistant.build import Unavailable
from skylink_care.staff_assistant.loop import StaffAssistant
from skylink_care.staff_assistant.mcp_client import ToolsUnreachable
from tests.integration.api.test_api import SECRET, token
from tests.unit.staff_assistant.test_loop import (
    CLEAR,
    NODE,
    ScriptedModel,
    StandInTools,
    answer,
    asks,
    call,
)

PATH = "/v1/staff-assistant/questions"
AGENT = token(Role.AGENT, subject="agent:anna")
QUESTION = f"Is {NODE} down? The customer on 98450 12345 says the internet is dead."


@asynccontextmanager
async def desk(db: Database, assistant: Any, **deps: Any) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        ApiDeps(database=db, jwt_secret=SECRET, env="test", staff_assistant=assistant, **deps)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://care.test"
    ) as http:
        yield http


def checks_the_node() -> StaffAssistant:
    model = ScriptedModel(
        asks(call("check_network_status", node_id=NODE)), answer(f"{NODE}: no outage reported.")
    )
    return StaffAssistant(LLMGateway(model), StandInTools())


async def trail_so_far(db: Database) -> int:
    async with db.connection() as conn:
        cursor = await conn.execute("SELECT coalesce(max(audit_id), 0) AS last FROM audit_log")
        row = await cursor.fetchone()
    return int(row["last"]) if row else 0


async def questions_since(db: Database, last: int) -> list[dict[str, Any]]:
    async with db.connection() as conn:
        cursor = await conn.execute(
            "SELECT correlation_id, actor, step, outcome, inputs, outputs, model, prompt_version"
            " FROM audit_log WHERE audit_id > %s AND step = 'staff_assistant.question'"
            " ORDER BY audit_id",
            (last,),
        )
        return [dict(row) for row in await cursor.fetchall()]


async def test_staff_are_given_the_answer_with_every_call_the_model_made(db: Database) -> None:
    async with desk(db, checks_the_node()) as http:
        response = await http.post(PATH, json={"question": QUESTION}, headers=AGENT)

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["answer"] == f"{NODE}: no outage reported."
    assert data["outcome"] == "ANSWERED"
    assert data["calls"] == [
        {
            "tool": "check_network_status",
            "arguments": {"node_id": NODE},
            "ok": True,
            "result": CLEAR,
            "error": None,
        }
    ]
    assert (data["turns"], data["model"]) == (2, "scripted-1")
    assert response.headers["Cache-Control"] == "no-store"


async def test_the_question_is_on_record_without_its_words(db: Database) -> None:
    last = await trail_so_far(db)

    async with desk(db, checks_the_node()) as http:
        await http.post(PATH, json={"question": QUESTION}, headers=AGENT)

    (entry,) = await questions_since(db, last)
    assert entry["actor"] == "staff:agent:anna"
    assert entry["outcome"] == "ANSWERED"
    assert entry["correlation_id"].startswith("assistant-")
    assert entry["inputs"] == {
        "question_chars": len(QUESTION),
        "role": "agent",
        "earlier_questions": 0,
    }
    assert entry["outputs"]["tools"] == ["check_network_status"]
    assert entry["outputs"]["refused"] == 0
    assert entry["model"] == "scripted-1"
    assert str(entry["prompt_version"]).startswith("staff_assistant@")
    kept = json.dumps(entry, default=str)
    assert "98450" not in kept
    assert "internet is dead" not in kept
    assert "no outage reported" not in kept


SO_FAR = [
    {"question": f"Is there an outage on {NODE}?", "answer": f"{NODE}: an outage is confirmed."},
    {"question": "Call the customer on 98450 12345?", "answer": "I cannot call anyone."},
]
FOLLOW_UP = "The customer's AL-AX18 has no Wi-Fi"


async def test_a_follow_up_is_asked_with_the_conversation_so_far(db: Database) -> None:
    model = ScriptedModel(answer("Which node serves the customer?"))

    async with desk(db, StaffAssistant(LLMGateway(model), StandInTools())) as http:
        response = await http.post(
            PATH, json={"question": FOLLOW_UP, "earlier": SO_FAR}, headers=AGENT
        )

    assert response.status_code == 200, response.text
    assert response.json()["data"]["answer"] == "Which node serves the customer?"
    (turn,) = model.asked
    assert turn.question == FOLLOW_UP
    first, second = turn.earlier
    assert (first.question, first.answer) == (SO_FAR[0]["question"], SO_FAR[0]["answer"])
    # Masked like the question itself before it reaches the model.
    assert "98450" not in second.question
    assert second.answer == "I cannot call anyone."


async def test_the_conversation_so_far_is_on_record_by_its_length_alone(db: Database) -> None:
    model = ScriptedModel(answer("Which node serves the customer?"))
    last = await trail_so_far(db)

    async with desk(db, StaffAssistant(LLMGateway(model), StandInTools())) as http:
        await http.post(PATH, json={"question": FOLLOW_UP, "earlier": SO_FAR}, headers=AGENT)

    (entry,) = await questions_since(db, last)
    assert entry["inputs"]["earlier_questions"] == 2
    kept = json.dumps(entry, default=str)
    assert "outage is confirmed" not in kept
    assert "98450" not in kept


ONE = {"question": "Is it down?", "answer": "No outage reported."}
# Eight exchanges of this size fill the room for the conversation exactly.
SHORT = {**ONE, "answer": "x" * (EARLIER_CHARS // EARLIER_QUESTIONS - len(ONE["question"]))}
# The longest a question and its answer may be. Three of them also fill the room exactly.
LONG = {"question": "q" * 500, "answer": "x" * EARLIER_ANSWER_CHARS}


@pytest.mark.parametrize(
    "earlier",
    [
        [ONE] * (EARLIER_QUESTIONS + 1),
        [{**ONE, "answer": "x" * (EARLIER_ANSWER_CHARS + 1)}],
        [SHORT] * (EARLIER_QUESTIONS - 1) + [{**SHORT, "answer": SHORT["answer"] + "x"}],
        [LONG] * 4,
        [{**ONE, "question": "ok"}],
        [{**ONE, "question": "x" * 501}],
        [{**ONE, "answer": "   "}],
        [{"question": "Is it down?"}],
        [{**ONE, "role": "system"}],
        "Is it down? No outage reported.",
    ],
    ids=[
        "more-than-the-desk-sends",
        "answer-too-long",
        "one-character-too-many-in-all",
        "longest-exchanges-past-the-room",
        "question-too-short",
        "question-too-long",
        "blank-answer",
        "no-answer",
        "a-field-of-its-own",
        "not-a-list",
    ],
)
async def test_the_conversation_sent_with_a_question_is_bounded(db: Database, earlier: Any) -> None:
    model = ScriptedModel()

    async with desk(db, StaffAssistant(LLMGateway(model), StandInTools())) as http:
        response = await http.post(
            PATH, json={"question": "Is it down?", "earlier": earlier}, headers=AGENT
        )

    assert response.status_code == 422
    assert model.asked == []


@pytest.mark.parametrize(
    "full",
    [[SHORT] * EARLIER_QUESTIONS, [LONG] * (EARLIER_CHARS // 2_000)],
    ids=["as-many-as-the-desk-sends", "the-longest-that-fit"],
)
async def test_as_much_conversation_as_the_desk_sends_is_taken(
    db: Database, full: list[dict[str, str]]
) -> None:
    model = ScriptedModel(answer("ok"))

    async with desk(db, StaffAssistant(LLMGateway(model), StandInTools())) as http:
        response = await http.post(
            PATH, json={"question": "Is it down?", "earlier": full}, headers=AGENT
        )

    assert response.status_code == 200, response.text
    assert sum(len(turn["question"]) + len(turn["answer"]) for turn in full) == EARLIER_CHARS
    assert len(model.asked[0].earlier) == len(full)


async def test_without_an_assistant_the_desk_is_told_why(db: Database) -> None:
    why = Unavailable("CARE_MCP_KEY is not set for the API, so it cannot reach the tools")

    async with desk(db, why) as http:
        response = await http.post(PATH, json={"question": QUESTION}, headers=AGENT)

    assert response.status_code == 503
    assert "CARE_MCP_KEY is not set" in response.json()["error"]["message"]


async def test_tools_that_cannot_be_reached_are_said_so_and_kept_on_record(db: Database) -> None:
    class Unreachable(StandInTools):
        @asynccontextmanager
        async def session(self) -> AsyncIterator[StandInTools]:
            raise ToolsUnreachable("the tools' server did not answer (ConnectError)")
            yield self  # pragma: no cover

    model = ScriptedModel()
    last = await trail_so_far(db)

    async with desk(db, StaffAssistant(LLMGateway(model), Unreachable())) as http:
        response = await http.post(PATH, json={"question": QUESTION}, headers=AGENT)

    assert response.status_code == 503
    assert response.json()["error"]["message"] == "the platform's tools cannot be reached just now"
    assert model.asked == []
    (entry,) = await questions_since(db, last)
    assert entry["outcome"] == "TOOLS_UNREACHABLE"


async def test_a_model_that_fails_is_said_so_with_the_calls_it_made(db: Database) -> None:
    from skylink_care.llm.base import LLMProviderError

    model = ScriptedModel(
        asks(call("check_network_status", node_id=NODE)), LLMProviderError("rate_limited")
    )

    async with desk(db, StaffAssistant(LLMGateway(model), StandInTools())) as http:
        response = await http.post(PATH, json={"question": QUESTION}, headers=AGENT)

    assert response.status_code == 200
    data = response.json()["data"]
    assert (data["answer"], data["outcome"], data["error"]) == (
        None,
        "MODEL_FAILED",
        "rate_limited",
    )
    assert [made["tool"] for made in data["calls"]] == ["check_network_status"]


async def test_one_person_cannot_ask_without_end_and_another_still_can(db: Database) -> None:
    model = ScriptedModel(*[answer("ok") for _ in range(3)])
    staff = StaffAssistant(LLMGateway(model), StandInTools())
    other = token(Role.SUPERVISOR, subject="supervisor:raj")

    async with desk(db, staff, staff_assistant_limit=per_minute(2)) as http:
        codes = [
            (await http.post(PATH, json={"question": "Is it down?"}, headers=AGENT)).status_code
            for _ in range(3)
        ]
        theirs = await http.post(PATH, json={"question": "Is it down?"}, headers=other)

    assert codes == [200, 200, 429]
    assert theirs.status_code == 200


@pytest.mark.parametrize("question", ["", "  ", "ok", "x" * 501])
async def test_a_question_is_a_few_words_and_no_more_than_a_paragraph(
    db: Database, question: str
) -> None:
    model = ScriptedModel()

    async with desk(db, StaffAssistant(LLMGateway(model), StandInTools())) as http:
        response = await http.post(PATH, json={"question": question}, headers=AGENT)

    assert response.status_code == 422
    assert model.asked == []


async def test_all_staff_together_cannot_ask_without_end(db: Database) -> None:
    model = ScriptedModel(*[answer("ok") for _ in range(3)])
    staff = StaffAssistant(LLMGateway(model), StandInTools())
    askers = [AGENT, token(Role.SUPERVISOR, subject="supervisor:raj"), token(Role.OPS)]

    async with desk(db, staff, staff_assistant_total_limit=per_minute(2)) as http:
        answers = [
            await http.post(PATH, json={"question": "Is it down?"}, headers=asker)
            for asker in askers
        ]

    assert [response.status_code for response in answers] == [200, 200, 429]
    assert "many questions just now" in answers[2].json()["error"]["message"]


async def test_a_fault_partway_through_is_said_so_and_kept_on_record(db: Database) -> None:
    class Lost(StandInTools):
        async def call(self, name: str, arguments: dict[str, Any]) -> Any:
            raise ConnectionResetError("the connection to the tools was lost")

    model = ScriptedModel(asks(call("check_network_status", node_id=NODE)), answer("never"))
    last = await trail_so_far(db)

    async with desk(db, StaffAssistant(LLMGateway(model), Lost())) as http:
        response = await http.post(PATH, json={"question": QUESTION}, headers=AGENT)

    assert response.status_code == 503
    message = response.json()["error"]["message"]
    assert message == "the staff assistant could not finish this question; ask again"
    (entry,) = await questions_since(db, last)
    assert (entry["outcome"], entry["outputs"]["error"]) == ("FAILED", "ConnectionResetError")
