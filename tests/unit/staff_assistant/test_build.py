"""The staff assistant is started by the API only when it has both a model that can be given
tools and the key of the MCP server. Without either the API starts all the same, and the desk is
told why the assistant does not answer."""

from __future__ import annotations

import os

import pytest

from skylink_care.config import Settings
from skylink_care.staff_assistant.build import Unavailable, build_staff_assistant
from skylink_care.staff_assistant.loop import StaffAssistant

KEY = "a-key-for-the-mcp-endpoint-0123456789"


@pytest.fixture(autouse=True)
def defaults_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """What this machine exports must not decide what is built."""
    for name in list(os.environ):
        if name.startswith("CARE_") or name in {"OPENAI_API_KEY", "ANTHROPIC_API_KEY"}:
            monkeypatch.delenv(name)


def settings(**values: str) -> Settings:
    return Settings(db_password="x", **values)  # type: ignore[arg-type]


def test_with_a_model_that_takes_tools_and_the_key_the_assistant_is_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-a-real-key")

    built = build_staff_assistant(settings(mcp_key=KEY, llm_provider="openai"))

    assert isinstance(built, StaffAssistant)


def test_without_the_mcp_key_the_desk_is_told_so() -> None:
    built = build_staff_assistant(settings(llm_provider="openai"))

    assert isinstance(built, Unavailable)
    assert "CARE_MCP_KEY" in built.why


def test_a_key_too_short_to_be_one_is_no_key() -> None:
    built = build_staff_assistant(settings(mcp_key="short", llm_provider="openai"))

    assert isinstance(built, Unavailable)
    assert "CARE_MCP_KEY" in built.why


@pytest.mark.parametrize("provider", ["offline", "simulated"])
def test_the_keyword_rules_cannot_be_given_tools(provider: str) -> None:
    built = build_staff_assistant(settings(mcp_key=KEY, llm_provider=provider))

    assert isinstance(built, Unavailable)
    assert "CARE_LLM_PROVIDER=openai" in built.why


def test_without_the_models_key_the_desk_is_told_so() -> None:
    built = build_staff_assistant(settings(mcp_key=KEY, llm_provider="openai"))

    assert isinstance(built, Unavailable)
    assert "OPENAI_API_KEY" in built.why
