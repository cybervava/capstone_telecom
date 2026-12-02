"""The staff desk's side of a conversation with the assistant: what the page keeps, and what it
sends back with a question. The page's behaviour itself was tried in a browser; these hold the
two promises that could drift without anyone noticing."""

from __future__ import annotations

import re
from importlib.resources import files

import pytest

from skylink_care.api.schemas import EARLIER_ANSWER_CHARS, EARLIER_CHARS, EARLIER_QUESTIONS

WEB = files("skylink_care") / "web"


def _constant(script: str, name: str) -> int:
    found = re.search(rf"^const {name} = (\d+);$", script, re.MULTILINE)
    assert found, f"{name} is not set in staff.js"
    return int(found.group(1))


def test_the_desk_sends_back_no_more_than_the_api_takes() -> None:
    """Past the API's bounds every question would be refused until the conversation was
    cleared, so the page cuts what it sends to the same bounds."""
    script = (WEB / "staff.js").read_text(encoding="utf-8")

    assert _constant(script, "EARLIER_QUESTIONS") == EARLIER_QUESTIONS
    assert _constant(script, "EARLIER_ANSWER_CHARS") == EARLIER_ANSWER_CHARS
    assert _constant(script, "EARLIER_CHARS") == EARLIER_CHARS


@pytest.mark.parametrize("asset", ["staff.js", "shared.js"])
def test_the_conversation_is_kept_by_the_page_alone(asset: str) -> None:
    """The conversation lives in the page's memory: nothing that outlasts the page, or that the
    next person at the desk could read, holds it."""
    script = (WEB / asset).read_text(encoding="utf-8")

    for store in ("localStorage", "sessionStorage", "indexedDB", "document.cookie"):
        assert store not in script, f"{asset} uses {store}"
