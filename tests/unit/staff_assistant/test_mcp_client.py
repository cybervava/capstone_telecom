"""The staff assistant as a client of an MCP server: what it is offered, what a call returns,
and a server it cannot reach.

The servers in the first part are small ones of the test's own. The second part puts the
platform's server behind its HTTP guard, as the API reaches it; no tool is called there, so the
tools behind it are a stand-in. What those tools answer is in
``tests/integration/test_staff_assistant_mcp.py``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from skylink_care.mcp_server.server import build_server, http_app
from skylink_care.staff_assistant.mcp_client import (
    McpToolBox,
    ToolsUnreachable,
    in_process,
    over_http,
)

KEY = "a-key-for-the-mcp-endpoint-0123456789"
PLATFORM_TOOLS = {
    "check_network_status",
    "search_router_guide",
    "quote_service_credit",
    "platform_status",
}


class Status(BaseModel):
    node_id: str
    state: str


def a_server() -> MCPServer:
    server = MCPServer("test", instructions="Read the answers carefully.")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    async def node_status(node_id: str) -> Status:
        """The status of a node."""
        if node_id == "NOWHERE":
            raise ToolError("The platform knows no node NOWHERE.")
        return Status(node_id=node_id, state="CONFIRMED_CLEAR")

    @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def apply_credit(amount_usd: int) -> str:
        """Writes a credit to the customer's bill."""
        return f"applied {amount_usd}"

    @server.tool()
    async def unmarked(value: int) -> int:
        """Says nothing of whether it writes."""
        return value

    return server


# --- a server of the test's own -------------------------------------------------------------------


async def test_only_tools_declared_to_only_read_are_offered() -> None:
    async with McpToolBox(in_process(a_server())).session() as session:
        offered = session.offered
        instructions = session.instructions

    assert [tool.name for tool in offered] == ["node_status"]
    (tool,) = offered
    assert tool.description == "The status of a node."
    assert tool.parameters["properties"]["node_id"]["type"] == "string"
    assert tool.parameters["required"] == ["node_id"]
    assert instructions == "Read the answers carefully."


async def test_a_tool_that_answers_gives_its_answer_as_data() -> None:
    async with McpToolBox(in_process(a_server())).session() as session:
        outcome = await session.call("node_status", {"node_id": "BLR-OLT-0002"})

    assert outcome.ok
    assert outcome.data == {"node_id": "BLR-OLT-0002", "state": "CONFIRMED_CLEAR"}


async def test_a_refusal_comes_back_in_the_tools_own_words() -> None:
    async with McpToolBox(in_process(a_server())).session() as session:
        outcome = await session.call("node_status", {"node_id": "NOWHERE"})

    assert not outcome.ok
    assert outcome.data is None
    assert "The platform knows no node NOWHERE." in outcome.text


async def test_arguments_the_server_does_not_take_are_refused_by_it() -> None:
    async with McpToolBox(in_process(a_server())).session() as session:
        outcome = await session.call("node_status", {"node": "BLR-OLT-0002"})

    assert not outcome.ok
    assert outcome.text


async def test_a_server_that_cannot_be_reached_is_said_to_be_unreachable() -> None:
    @asynccontextmanager
    async def nowhere() -> AsyncIterator[Client]:
        raise ConnectionRefusedError("nothing listens there")
        yield  # pragma: no cover

    with pytest.raises(ToolsUnreachable, match="ConnectionRefusedError"):
        async with McpToolBox(nowhere).session():
            pass


async def test_a_fault_while_the_question_is_answered_is_not_taken_for_an_unreachable_server() -> (
    None
):
    with pytest.raises(KeyError):
        async with McpToolBox(in_process(a_server())).session():
            raise KeyError("a fault of the caller's own")


# --- the platform's server, behind its HTTP guard -------------------------------------------------


def guarded(**options: Any) -> Any:
    return http_app(build_server(SimpleNamespace()), key=KEY, **options)  # type: ignore[arg-type]


@asynccontextmanager
async def served(app: Any) -> AsyncIterator[httpx2.ASGITransport]:
    """The application started, and a transport that reaches it without a socket."""
    async with app.app.router.lifespan_context(app.app):
        yield httpx2.ASGITransport(app=app)


async def test_with_the_key_the_platforms_four_tools_are_offered_over_http() -> None:
    app = guarded()

    async with (
        served(app) as transport,
        McpToolBox(
            over_http("http://127.0.0.1:8082/mcp", KEY, transport=transport)
        ).session() as session,
    ):
        names = {tool.name for tool in session.offered}

    assert names == PLATFORM_TOOLS


async def test_with_another_key_the_tools_cannot_be_reached() -> None:
    wrong = "another-key-0123456789"

    async with served(guarded()) as transport:
        with pytest.raises(ToolsUnreachable):
            async with McpToolBox(
                over_http("http://127.0.0.1:8082/mcp", wrong, transport=transport)
            ).session():
                pass


async def test_in_the_container_stack_the_server_is_reached_by_its_service_name() -> None:
    """``docker-compose.yml`` allows the name ``mcp:8082``: the API reaches the server by it."""
    url = "http://mcp:8082/mcp"

    async with served(guarded()) as transport:
        with pytest.raises(ToolsUnreachable):
            async with McpToolBox(over_http(url, KEY, transport=transport)).session():
                pass
    async with (
        served(guarded(allowed_hosts=["mcp:8082"])) as transport,
        McpToolBox(over_http(url, KEY, transport=transport)).session() as session,
    ):
        assert {tool.name for tool in session.offered} == PLATFORM_TOOLS
