"""The staff assistant with the platform's own MCP server behind it: the model is offered the
server's four tools, and what it asks for is answered by them, on the same data and rules as the
platform's agents. The model is scripted; the server is in this process, as the SDK's own
client reaches it.
"""

from __future__ import annotations

import json
from datetime import UTC
from pathlib import Path

import pytest

from mock_oss.clock import ManualClock
from skylink_care.adapters.gateway import OssGateway
from skylink_care.config import Settings
from skylink_care.db.database import Database
from skylink_care.llm.gateway import LLMGateway
from skylink_care.mcp_server.server import INSTRUCTIONS, build_server
from skylink_care.mcp_server.tools import CareTools, build_tools
from skylink_care.pipelines.reference_loader import load_reference
from skylink_care.staff_assistant.loop import Outcome, StaffAssistant
from skylink_care.staff_assistant.mcp_client import McpToolBox, in_process
from tests.integration.test_mcp_server import a_node, calls_since, trail_so_far
from tests.support.stack import Simulator
from tests.unit.staff_assistant.test_loop import ScriptedModel, answer, asks, call

TOOLS = {"check_network_status", "search_router_guide", "quote_service_credit", "platform_status"}


@pytest.fixture
async def tools(
    db: Database,
    datapack: Path,
    gateway: OssGateway,
    care_settings: Settings,
    stack_clock: ManualClock,
) -> CareTools:
    await load_reference(db, datapack)
    return build_tools(care_settings, db, gateway, now=lambda: stack_clock.now().astimezone(UTC))


def staff_assistant(model: ScriptedModel, tools: CareTools) -> StaffAssistant:
    return StaffAssistant(LLMGateway(model), McpToolBox(in_process(build_server(tools))))


async def test_the_model_is_offered_the_four_tools_with_the_servers_instructions(
    tools: CareTools,
) -> None:
    model = ScriptedModel(answer("Ask me about a node."))

    await staff_assistant(model, tools).ask("What can you do?", correlation_id="assistant-t")

    (first,) = model.asked
    assert {tool.name for tool in first.tools} == TOOLS
    assert all(tool.description and tool.parameters for tool in first.tools)
    assert INSTRUCTIONS.split(".")[0] in first.system_prompt


async def test_a_node_is_checked_by_the_platforms_rule_and_the_call_is_on_record(
    tools: CareTools, simulator: Simulator, db: Database
) -> None:
    node = await a_node(simulator)
    model = ScriptedModel(asks(call("check_network_status", node_id=node)), answer("Clear."))
    last = await trail_so_far(db)

    result = await staff_assistant(model, tools).ask(f"Is {node} down?", correlation_id="a-1")

    assert result.outcome is Outcome.ANSWERED
    (made,) = result.calls
    assert made.ok
    assert made.result is not None
    assert (made.result["node_id"], made.result["state"]) == (node, "CONFIRMED_CLEAR")
    (shown,) = model.asked[1].history[0].results
    assert json.loads(shown.content)["state"] == "CONFIRMED_CLEAR"
    # The server keeps its own record of the call, as for any client.
    assert [entry["step"] for entry in await calls_since(db, last)] == [
        "mcp.tool:check_network_status"
    ]


async def test_an_argument_out_of_the_tools_bounds_is_refused_by_the_server_and_told_back(
    tools: CareTools,
) -> None:
    model = ScriptedModel(
        asks(call("check_network_status", node_id="not a node id!")), answer("Not a node id.")
    )

    result = await staff_assistant(model, tools).ask("Is it down?", correlation_id="a-2")

    (made,) = result.calls
    assert not made.ok
    assert made.error
    (shown,) = model.asked[1].history[0].results
    assert shown.is_error


async def test_a_credit_is_quoted_by_the_policy_engine_and_nothing_is_applied(
    tools: CareTools,
) -> None:
    model = ScriptedModel(
        asks(
            call(
                "quote_service_credit",
                service_type="broadband",
                monthly_fee_usd="60.00",
                outage_minutes=360,
            )
        ),
        answer("A quotation."),
    )

    result = await staff_assistant(model, tools).ask(
        "What would a 6-hour outage credit be on a $60 broadband plan?", correlation_id="a-3"
    )

    (made,) = result.calls
    assert made.ok
    assert made.result is not None
    assert made.result["eligible"] is True
    assert made.result["policy_id"]
    assert "Nothing is applied" in made.result["note"]
