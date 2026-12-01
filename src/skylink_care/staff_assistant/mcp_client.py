"""The staff assistant's side of the Model Context Protocol: a client of the platform's MCP
server (``care-mcp``).

The tools are not written down here. They are listed from the server at the start of every
question, as any MCP client lists them, and a tool is offered to the model only if its server
declares that it only reads (``read_only_hint``). A tool added to the server later that writes
is therefore never offered, whatever its name.

A question opens a session of its own and closes it again: the server keeps none over HTTP.
Over HTTP the client presents the key the server asks of every client (``CARE_MCP_KEY``); in
the tests it reaches a server in the same process.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer
from mcp.types import Tool

from skylink_care.llm.base import ToolSpec

# How long the client waits for the server: to connect, and for one answer.
HTTP_TIMEOUT_SECONDS = 10.0
CALL_TIMEOUT_SECONDS = 10.0

Connect = Callable[[], AbstractAsyncContextManager[Client]]


class ToolsUnreachable(Exception):  # noqa: N818 - said to the desk as it is
    """The server could not be reached, or would not list its tools. Nothing was asked."""


@dataclass(frozen=True)
class ToolOutcome:
    """What one call returned: the tool's structured answer when it answered, and its words
    (an answer that has no structure, or why it refused)."""

    ok: bool
    data: dict[str, Any] | None = None
    text: str = ""


class ToolSession(Protocol):
    """The tools of one question: what was offered, and a way to call one of them."""

    @property
    def offered(self) -> Sequence[ToolSpec]: ...

    @property
    def instructions(self) -> str: ...

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome: ...


class ToolBox(Protocol):
    def session(self) -> AbstractAsyncContextManager[ToolSession]: ...


class McpToolBox:
    def __init__(self, connect: Connect) -> None:
        self._connect = connect

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ToolSession]:
        """A session with the tools listed. A server that cannot be reached, or will not list
        its tools, is ``ToolsUnreachable``; a fault of the question's own goes through as it
        is."""
        try:
            async with AsyncExitStack() as stack:
                try:
                    client = await stack.enter_async_context(self._connect())
                    listed = await client.list_tools()
                except Exception as exc:
                    why = f"the tools' server did not answer ({_named(exc)})"
                    raise ToolsUnreachable(why) from exc
                offered = tuple(_spec(tool) for tool in listed.tools if _only_reads(tool))
                yield _McpSession(client, offered, client.instructions or "")
        except BaseExceptionGroup as group:
            # The client's task group wraps whatever ended the session, the question's own
            # fault included. One fault is given back as itself, with its own cause.
            inner = _alone(group)
            raise inner from inner.__cause__


class _McpSession:
    def __init__(self, client: Client, offered: tuple[ToolSpec, ...], instructions: str) -> None:
        self._client = client
        self._offered = offered
        self._instructions = instructions

    @property
    def offered(self) -> Sequence[ToolSpec]:
        return self._offered

    @property
    def instructions(self) -> str:
        return self._instructions

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        """One call. Never raises: a server that fails mid-question is an outcome the model is
        told of, like a refusal."""
        try:
            result = await self._client.call_tool(
                name, arguments, read_timeout_seconds=CALL_TIMEOUT_SECONDS
            )
        except Exception as exc:
            return ToolOutcome(ok=False, text=f"the tool could not be reached ({_named(exc)})")
        words = " ".join(getattr(part, "text", "") for part in result.content).strip()
        if result.is_error:
            return ToolOutcome(ok=False, text=words or "the tool refused without saying why")
        data = result.structured_content
        return ToolOutcome(ok=True, data=dict(data) if data is not None else None, text=words)


def in_process(server: MCPServer) -> Connect:
    """A server in this process: for the tests, and for a client that is part of it."""
    return lambda: Client(server, read_timeout_seconds=CALL_TIMEOUT_SECONDS)


def over_http(url: str, key: str, *, transport: httpx2.AsyncBaseTransport | None = None) -> Connect:
    """The server at ``url`` over Streamable HTTP, with ``key`` as the bearer token."""

    @asynccontextmanager
    async def connect() -> AsyncIterator[Client]:
        async with (
            httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {key}"},
                timeout=HTTP_TIMEOUT_SECONDS,
                transport=transport,
            ) as http,
            Client(
                streamable_http_client(url, http_client=http),
                read_timeout_seconds=CALL_TIMEOUT_SECONDS,
            ) as client,
        ):
            yield client

    return connect


def _only_reads(tool: Tool) -> bool:
    return tool.annotations is not None and tool.annotations.read_only_hint is True


def _spec(tool: Tool) -> ToolSpec:
    return ToolSpec(
        name=tool.name, description=tool.description or "", parameters=dict(tool.input_schema)
    )


def _named(exc: BaseException) -> str:
    """A fault by its kind. A group of them, as a transport's task group raises, by the first."""
    if isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        return _named(exc.exceptions[0])
    return type(exc).__name__


def _alone(group: BaseExceptionGroup[BaseException]) -> BaseException:
    """The one fault inside a group of one, however deeply nested; the group itself when it
    holds more than one."""
    inner: BaseException = group
    while isinstance(inner, BaseExceptionGroup) and len(inner.exceptions) == 1:
        inner = inner.exceptions[0]
    return inner


def as_json(data: dict[str, Any]) -> str:
    """A structured answer as the model is shown it."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
