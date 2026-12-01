"""The staff assistant as the API process starts it, or why it cannot.

It needs two things the rest of the API does not: a model that can be given tools, and the key
of the platform's MCP server. Without either the API starts all the same, and the desk is told
why the assistant does not answer.
"""

from __future__ import annotations

from dataclasses import dataclass

from skylink_care.config import MissingSecretError, Settings
from skylink_care.llm.gateway import build_gateway
from skylink_care.staff_assistant.loop import StaffAssistant
from skylink_care.staff_assistant.mcp_client import McpToolBox, over_http


@dataclass(frozen=True)
class Unavailable:
    """The assistant is not running in this process, for this reason (said to the desk)."""

    why: str


NOT_CONFIGURED = Unavailable("it is not configured in this process")


def build_staff_assistant(settings: Settings) -> StaffAssistant | Unavailable:
    key = settings.mcp_key_for_http()
    if key is None:
        return Unavailable("CARE_MCP_KEY is not set for the API, so it cannot reach the tools")
    try:
        gateway = build_gateway(settings)
    except MissingSecretError as exc:
        return Unavailable(f"the model cannot be reached: {exc}")
    if not gateway.uses_tools:
        return Unavailable(
            f"the configured model ({settings.llm_provider}) is not given tools here;"
            " the staff assistant needs CARE_LLM_PROVIDER=openai"
        )
    return StaffAssistant(gateway, McpToolBox(over_http(settings.staff_assistant_mcp_url, key)))
