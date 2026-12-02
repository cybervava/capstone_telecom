"""Prompts are Markdown files shipped with the package and versioned by their content.

Changing a prompt changes its version string, and that string is written to the audit trail with
every call, so any answer can be traced to the exact prompt text that produced it.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from skylink_care.llm.base import EarlierQuestion, GuideSection

# "<" and ">" that are not part of a masking token such as <PHONE_1> or <NAME>.
_ANGLE = re.compile(r"<(?![A-Z_]+(?:_\d+)?>)|(?<![A-Z\d])>")
_LOOKALIKE = {"<": "\u2039", ">": "\u203a"}
# A double quote inside a tag's attribute, swapped for a look-alike for the same reason.
_QUOTE_LOOKALIKE = "\u2033"


@dataclass(frozen=True)
class Prompt:
    name: str
    text: str
    version: str


@lru_cache(maxsize=32)
def load_prompt(name: str) -> Prompt:
    """Load ``llm/prompts/<name>.md``. The version is ``<name>@<first 12 hex of SHA-256>``."""
    source = resources.files("skylink_care.llm") / "prompts" / f"{name}.md"
    if not source.is_file():
        raise FileNotFoundError(f"prompt not found: {name}")
    text = source.read_text(encoding="utf-8").strip()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return Prompt(name=name, text=text, version=f"{name}@{digest}")


def customer_message(masked_text: str) -> str:
    """The customer's masked text as a model is given it: wrapped in tags, so it reads as data."""
    return f"<customer_message>\n{as_data(masked_text)}\n</customer_message>"


def as_data(masked_text: str) -> str:
    """Make the customer's text unable to close the tag it is wrapped in.

    Angle brackets are swapped for look-alike characters, except around the masking tokens
    (``<PHONE_1>``), which the prompt refers to.
    """
    return _ANGLE.sub(lambda match: _LOOKALIKE[match.group(0)], masked_text)


def guide_question(masked_text: str, sections: Sequence[GuideSection]) -> str:
    """What a model is given to say which guide section answers a customer: their masked
    words, and the sections found for them. Both are wrapped in tags and neither can close its
    tag, so that a line of a guide reads as data as much as a line of the customer's does."""
    shown = "\n".join(
        f'<section id="{_attribute(section.section_id)}" title="{_attribute(section.title)}">\n'
        f"{as_data(section.body)}\n</section>"
        for section in sections
    )
    return f"{customer_message(masked_text)}\n<guide_sections>\n{shown}\n</guide_sections>"


def staff_question(masked_text: str, earlier: Sequence[EarlierQuestion] = ()) -> str:
    """A question of a member of staff, masked and wrapped in tags like a customer's message.

    The conversation before it, when there is one, comes first, oldest first: each earlier
    question and the answer the desk was shown, masked as well. The desk sends it, so it is
    data like the question, and none of it can close the tag it is wrapped in."""
    asked = f"<staff_question>\n{as_data(masked_text)}\n</staff_question>"
    if not earlier:
        return asked
    so_far = "".join(
        f"<question>\n{as_data(turn.question)}\n</question>\n"
        f"<answer>\n{as_data(turn.answer)}\n</answer>\n"
        for turn in earlier
    )
    return f"<earlier_conversation>\n{so_far}</earlier_conversation>\n{asked}"


def with_server_instructions(prompt_text: str, instructions: str) -> str:
    """The staff assistant's prompt, and after it what the tools' server says about using its
    answers. The server is the platform's own; its words are still given as data."""
    if not instructions.strip():
        return prompt_text
    return (
        f"{prompt_text}\n\nThe server of the tools says this about using what they return:\n"
        f"<tool_server_instructions>\n{as_data(instructions.strip())}\n</tool_server_instructions>"
    )


def _attribute(value: str) -> str:
    return as_data(" ".join(value.split())).replace('"', _QUOTE_LOOKALIKE)
