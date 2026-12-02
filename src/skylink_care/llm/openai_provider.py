"""OpenAI provider, through the official OpenAI SDK (Chat Completions).

The request is the Claude provider's in OpenAI's shape: the system prompt, the masked customer
text wrapped in tags so it reads as data, and a strict JSON-schema response format so the answer
always parses. Two things are asked this way: what a message says (``read_contact``), and
which of the guide sections found for a customer answers them (``answer_from_guide``).
``store`` is false, so OpenAI keeps no copy for its dashboards or evals, and nothing that tells
customers apart (no ``user``, ``safety_identifier`` or ``metadata``) is sent beside the masked
text. Reasoning effort is ``low`` by default because both are classification. Any failure is
raised as ``LLMProviderError``; the gateway then answers from the offline rules, so a model
problem can slow the platform down but never stop it.

A third question has no closed shape: a turn of the staff desk's assistant (``next_turn``). The
model is offered the platform's read-only tools as functions and answers in words, or asks for
some of them; it is shown again what it asked for and what came back, and, before the question,
the conversation so far as data. ``store`` is false there too, and nothing that tells staff
apart is sent. Such a turn may take longer than the client's default limit, and it is sent
without reasoning: Chat Completions refuses function tools with a reasoning effort for
gpt-5.4-mini ("use /v1/responses or set reasoning_effort to 'none'"), found on the first live
call.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from typing import Any

import openai

from skylink_care.llm.base import (
    GUIDE_SCHEMA,
    STAFF_TURN_TIMEOUT_SECONDS,
    TRIAGE_SCHEMA,
    EarlierQuestion,
    Exchange,
    GuideAnswer,
    LLMProviderError,
    ModelTurn,
    ToolCall,
    ToolSpec,
    TriageReading,
    Usage,
    parse_answer,
)
from skylink_care.llm.prompts import customer_message, staff_question

DEFAULT_MAX_COMPLETION_TOKENS = 2048  # reasoning at low effort plus a small JSON answer
# A staff answer may quote a guide's steps word for word: more room than a JSON reading needs.
TOOL_TURN_MAX_COMPLETION_TOKENS = 4096
# The reasoning effort that leaves the parameter out, for a model without reasoning
# (gpt-4.1, gpt-4o): those reject it.
OMIT_REASONING = "omit"
# The effort a turn with tools is sent with, for a model that takes one at all.
TOOL_TURN_REASONING_EFFORT = "none"
SCHEMA_NAME = "triage_reading"
GUIDE_SCHEMA_NAME = "guide_answer"


class OpenAIProvider:
    name = "openai"

    def __init__(
        self,
        client: openai.AsyncOpenAI,
        *,
        model: str,
        reasoning_effort: str = "low",
        max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    ) -> None:
        self._client = client
        self.model = model
        self._reasoning_effort = reasoning_effort
        self._max_completion_tokens = max_completion_tokens

    async def read_contact(
        self, masked_text: str, *, system_prompt: str
    ) -> tuple[TriageReading, Usage]:
        text, usage = await self._ask(
            system_prompt, customer_message(masked_text), SCHEMA_NAME, TRIAGE_SCHEMA
        )
        return parse_answer(TriageReading, text), usage

    async def answer_from_guide(
        self, question: str, *, system_prompt: str
    ) -> tuple[GuideAnswer, Usage]:
        """``question`` is the masked customer text and the sections found, already wrapped
        as data (``prompts.guide_question``)."""
        text, usage = await self._ask(system_prompt, question, GUIDE_SCHEMA_NAME, GUIDE_SCHEMA)
        return parse_answer(GuideAnswer, text), usage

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
        """One turn of the staff assistant. ``question`` and ``earlier``, the conversation
        before it, are already masked. With ``tools_allowed`` false the tools stay declared,
        since the history names them, and the model must answer in words."""
        request: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": staff_question(question, earlier)},
                *_shown_again(history),
            ],
            "max_completion_tokens": max(
                self._max_completion_tokens, TOOL_TURN_MAX_COMPLETION_TOKENS
            ),
            "store": False,
            # The client's own limit is the gateway's for a customer's message. A staff turn
            # has longer, so the SDK must not give up on it first.
            "timeout": STAFF_TURN_TIMEOUT_SECONDS,
        }
        if tools:
            request["tools"] = [_function(tool) for tool in tools]
            request["tool_choice"] = "auto" if tools_allowed else "none"
        if self._reasoning_effort != OMIT_REASONING:
            request["reasoning_effort"] = TOOL_TURN_REASONING_EFFORT
        response = await self._send(request)
        message = _usable_choice(response).message
        calls = tuple(
            _call_of(item, index)
            for index, item in enumerate(getattr(message, "tool_calls", None) or ())
        )
        text = getattr(message, "content", None)
        answer = str(text) if text is not None and str(text).strip() else None
        if answer is None and not calls:
            raise LLMProviderError("protocol", "neither an answer nor a tool call")
        return ModelTurn(text=answer, calls=calls), _usage_of(response)

    async def _ask(
        self, system_prompt: str, content: str, schema_name: str, schema: dict[str, Any]
    ) -> tuple[str, Usage]:
        """One question, answered in one closed shape. Returns the answer's text."""
        request: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            },
            "max_completion_tokens": self._max_completion_tokens,
            "store": False,
        }
        if self._reasoning_effort != OMIT_REASONING:
            request["reasoning_effort"] = self._reasoning_effort
        response = await self._send(request)
        text = getattr(_usable_choice(response).message, "content", None)
        if text is None:
            raise LLMProviderError("protocol", "no content in the response")
        return str(text), _usage_of(response)

    async def _send(self, request: dict[str, Any]) -> Any:
        # The request is assembled as a plain dict, so the SDK's overloads cannot be checked here;
        # the unit tests pin its exact shape instead.
        api: Any = self._client.chat.completions
        try:
            return await api.create(**request)
        except openai.APITimeoutError as exc:
            raise LLMProviderError("timeout") from exc
        except openai.APIConnectionError as exc:
            raise LLMProviderError("connection") from exc
        except openai.RateLimitError as exc:
            raise LLMProviderError("rate_limited") from exc
        except openai.AuthenticationError as exc:
            raise LLMProviderError("authentication") from exc
        except openai.BadRequestError as exc:
            raise LLMProviderError("bad_request", str(exc)[:200]) from exc
        except openai.APIStatusError as exc:
            raise LLMProviderError(f"http_{exc.status_code}") from exc
        except openai.APIError as exc:
            # Anything else the SDK raises, e.g. a response it could not validate.
            raise LLMProviderError("api_error", type(exc).__name__) from exc


def _usable_choice(response: Any) -> Any:
    """The one choice of a response, or the reason it cannot be used."""
    choices = getattr(response, "choices", None)
    if not choices:
        raise LLMProviderError("protocol", "no choice in the response")
    choice = choices[0]
    if getattr(choice.message, "refusal", None):
        raise LLMProviderError("refusal")
    if choice.finish_reason == "content_filter":
        raise LLMProviderError("refusal", "content_filter")
    if choice.finish_reason == "length":
        raise LLMProviderError("truncated")
    return choice


def _usage_of(response: Any) -> Usage:
    usage = getattr(response, "usage", None)
    return Usage(
        input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        model=getattr(response, "model", None),
    )


def _function(tool: ToolSpec) -> dict[str, Any]:
    """A tool as Chat Completions declares a function. Not strict: the server checks every
    argument against the same schema, and a refusal goes back to the model in words."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def _shown_again(history: Sequence[Exchange]) -> Iterator[dict[str, Any]]:
    """Each earlier turn as the model wrote it, then what each of its calls returned."""
    for exchange in history:
        yield {
            "role": "assistant",
            "content": exchange.turn.text,
            "tool_calls": [
                {
                    "id": call.call_id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.raw_arguments},
                }
                for call in exchange.turn.calls
            ],
        }
        for result in exchange.results:
            yield {"role": "tool", "tool_call_id": result.call_id, "content": result.content}


def _call_of(item: Any, index: int) -> ToolCall:
    """A call as the model wrote it. Arguments that are not a JSON object are kept as written
    and not read: the call is then answered with an error and never made. A call without an id
    is given one, so that its answer can name it."""
    function = getattr(item, "function", None)
    written = str(getattr(function, "arguments", None) or "")
    try:
        read = json.loads(written) if written.strip() else {}
    except json.JSONDecodeError:
        read = None
    return ToolCall(
        call_id=str(getattr(item, "id", None) or f"call_{index}"),
        name=str(getattr(function, "name", "") or ""),
        raw_arguments=written,
        arguments=read if isinstance(read, dict) else None,
    )
