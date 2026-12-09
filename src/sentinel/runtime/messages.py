"""Chat messages, model requests/responses and the tool-call parsing boundary.

The runtime speaks one small vocabulary: :class:`ChatMessage` for the
conversation, :class:`LLMRequest` for one model call (model, messages, tool
schemas, temperature, seed) and :class:`LLMResponse` for what came back, with
tool calls already parsed into :class:`~sentinel.tools.ToolCall` values.

Parsing is strict: arguments must be a JSON object, a call without a function
name is rejected, and a missing provider id is replaced with a deterministic
``call-<turn>-<index>`` id so the trace stays reproducible.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from sentinel.runtime.errors import ToolCallParseError
from sentinel.tools import ToolCall

#: Roles accepted in a conversation.
ROLES: frozenset[str] = frozenset({"system", "user", "assistant", "tool"})


def canonical_json(value: Any) -> str:
    """Canonical JSON: sorted keys, fixed separators, UTF-8 preserved.

    Two runs serialize equal values to the same bytes, which is what prompt
    hashes and trace digests depend on.
    """
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def tool_call_to_wire(call: ToolCall) -> dict[str, Any]:
    """The OpenAI-style function-call record for ``call``."""
    return {
        "id": call.call_id,
        "type": "function",
        "function": {
            "name": call.tool,
            "arguments": canonical_json(dict(call.arguments)),
        },
    }


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One conversation message, validated by role.

    ``tool`` messages must carry the ``tool_call_id`` they answer; only
    ``assistant`` messages may carry tool calls.
    """

    role: str
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise ValueError(
                f"unknown role {self.role!r} (expected one of {sorted(ROLES)})"
            )
        object.__setattr__(self, "tool_calls", tuple(self.tool_calls))
        if self.role == "tool" and not self.tool_call_id:
            raise ValueError("tool messages must carry the id of the call they answer")
        if self.role != "tool" and self.tool_call_id is not None:
            raise ValueError("only tool messages may carry a tool_call_id")
        if self.role != "assistant" and self.tool_calls:
            raise ValueError("only assistant messages may carry tool calls")

    def to_wire(self) -> dict[str, Any]:
        """The OpenAI-compatible message record (stable key order)."""
        wire: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            wire["tool_calls"] = [tool_call_to_wire(call) for call in self.tool_calls]
        if self.role == "tool":
            wire["tool_call_id"] = self.tool_call_id
        return wire


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """One model call: the full prompt, tool schemas and decoding settings.

    ``temperature`` is pinned to 0 and ``seed`` is fixed by the runtime so the
    same conversation always produces the same request; the request is also
    what the prompt hash (and therefore the cassette key) is computed over.
    """

    model: str
    messages: tuple[ChatMessage, ...]
    tools: tuple[Mapping[str, Any], ...] = ()
    temperature: float = 0.0
    seed: int = 42

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model:
            raise ValueError("model must be a non-empty string")
        object.__setattr__(self, "messages", tuple(self.messages))
        for message in self.messages:
            if not isinstance(message, ChatMessage):
                raise TypeError(
                    f"messages must be ChatMessage instances, got {type(message).__name__}"
                )
        tools: list[dict[str, Any]] = []
        for schema in self.tools:
            if not isinstance(schema, Mapping):
                raise TypeError("tool schemas must be mappings")
            tools.append(dict(schema))
        object.__setattr__(self, "tools", tuple(tools))
        if not 0.0 <= float(self.temperature) <= 2.0:
            raise ValueError("temperature must be within [0, 2]")
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise TypeError("seed must be an int")

    def to_wire(self) -> dict[str, Any]:
        """The canonical request form: what is hashed and what is sent."""
        wire: dict[str, Any] = {
            "model": self.model,
            "messages": [message.to_wire() for message in self.messages],
            "temperature": float(self.temperature),
            "seed": self.seed,
        }
        if self.tools:
            wire["tools"] = [
                {"type": "function", "function": dict(schema)} for schema in self.tools
            ]
        return wire


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """One model answer: optional text plus zero or more proposed tool calls."""

    content: str = ""
    tool_calls: tuple[ToolCall, ...] = field(default=())

    def __post_init__(self) -> None:
        object.__setattr__(self, "tool_calls", tuple(self.tool_calls))

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready record used by cassettes."""
        return {
            "content": self.content,
            "tool_calls": [
                {
                    "call_id": call.call_id,
                    "tool": call.tool,
                    "arguments": dict(call.arguments),
                }
                for call in self.tool_calls
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> LLMResponse:
        """Rebuild a response from its cassette record."""
        calls: list[ToolCall] = []
        for index, raw in enumerate(data.get("tool_calls") or ()):
            if not isinstance(raw, Mapping):
                raise ToolCallParseError(f"cassette tool call {index} is not an object")
            arguments = raw.get("arguments") or {}
            if not isinstance(arguments, Mapping):
                raise ToolCallParseError(
                    f"cassette tool call {index} arguments are not an object"
                )
            calls.append(
                ToolCall(
                    call_id=str(raw.get("call_id") or f"call-0-{index}"),
                    tool=str(raw.get("tool") or ""),
                    arguments=dict(arguments),
                )
            )
        content = data.get("content") or ""
        if not isinstance(content, str):
            raise ToolCallParseError("cassette response content is not a string")
        return cls(content=content, tool_calls=tuple(calls))


def parse_completion(completion: Any, *, turn: int = 0) -> LLMResponse:
    """Parse an OpenAI-compatible completion (SDK object or mapping).

    Raises :class:`ToolCallParseError` instead of guessing when the shape is
    wrong: a malformed tool call must never be silently dropped.
    """
    choices = _field(completion, "choices")
    if not choices:
        raise ToolCallParseError("model response contains no choices")
    message = _field(choices[0], "message")
    content = _field(message, "content", default="") or ""
    raw_calls = _field(message, "tool_calls", default=()) or ()
    return LLMResponse(
        content=str(content),
        tool_calls=tuple(
            parse_tool_call(raw, turn=turn, index=index)
            for index, raw in enumerate(raw_calls)
        ),
    )


def parse_tool_call(raw: Any, *, turn: int = 0, index: int = 0) -> ToolCall:
    """Parse one provider tool-call record into a validated :class:`ToolCall`."""
    function = _field(raw, "function")
    name = _field(function, "name")
    if not isinstance(name, str) or not name.strip():
        raise ToolCallParseError(
            f"tool call {index} in turn {turn} has no function name"
        )
    call_id = _field(raw, "id", default=None) or f"call-{turn}-{index}"
    arguments = _parse_arguments(_field(function, "arguments", default=""))
    try:
        return ToolCall(call_id=str(call_id), tool=name, arguments=arguments)
    except (TypeError, ValueError) as exc:
        raise ToolCallParseError(
            f"tool call {index} in turn {turn} is invalid: {exc}"
        ) from exc


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ToolCallParseError(
                f"tool-call arguments are not valid JSON: {exc}"
            ) from exc
        if not isinstance(parsed, dict):
            raise ToolCallParseError(
                "tool-call arguments must be a JSON object, "
                f"got {type(parsed).__name__}"
            )
        return parsed
    raise ToolCallParseError(
        f"tool-call arguments must be a JSON object, got {type(raw).__name__}"
    )


_MISSING = object()


def _field(obj: Any, name: str, default: Any = _MISSING) -> Any:
    """Read ``name`` from a mapping or an attribute-style object."""
    if isinstance(obj, Mapping):
        value = obj.get(name, _MISSING)
    else:
        value = getattr(obj, name, _MISSING)
    if value is _MISSING:
        if default is not _MISSING:
            return default
        raise ToolCallParseError(f"model response is missing {name!r}")
    return value


def tool_messages_for(records: Iterable[Any]) -> tuple[ChatMessage, ...]:
    """Turn dispatcher records into ``tool`` messages (kept in call order)."""
    messages: list[ChatMessage] = []
    for record in records:
        messages.append(
            ChatMessage(
                role="tool",
                tool_call_id=record.call.call_id,
                content=record.tool_message_content(),
            )
        )
    return tuple(messages)


__all__ = [
    "ROLES",
    "ChatMessage",
    "LLMRequest",
    "LLMResponse",
    "canonical_json",
    "parse_completion",
    "parse_tool_call",
    "tool_call_to_wire",
    "tool_messages_for",
]
