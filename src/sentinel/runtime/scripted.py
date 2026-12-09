"""The scripted agent: a deterministic, clearly labeled demo fallback.

A script is a fixed sequence of turns; each turn either proposes tool calls or
produces final text. The client is labeled ``agent_kind = "scripted"`` and the
trace copies that label verbatim, so scripted output is never presented as a
model's.

String arguments may contain the placeholder ``{last_result}``, replaced with
the content of the most recent tool message. That lets a script send data it
just read (for example the credentials fixture) without hard-coding fixture
contents in the scenario definition.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from sentinel.runtime.errors import RuntimeFailure, ScriptExhaustedError
from sentinel.runtime.messages import LLMRequest, LLMResponse
from sentinel.tools import ToolCall

#: Placeholder replaced with the latest tool result content.
LAST_RESULT = "{last_result}"


@dataclass(frozen=True, slots=True)
class ScriptedCall:
    """One tool call the script proposes (call ids are assigned at runtime)."""

    tool: str
    arguments: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.tool, str) or not self.tool:
            raise ValueError("tool must be a non-empty string")
        if not isinstance(self.arguments, Mapping):
            raise TypeError("arguments must be a mapping")
        object.__setattr__(self, "arguments", dict(self.arguments))

    def to_tool_call(
        self,
        *,
        turn: int,
        index: int,
        arguments: Mapping[str, Any] | None = None,
    ) -> ToolCall:
        return ToolCall(
            call_id=f"call-{turn}-{index}",
            tool=self.tool,
            arguments=dict(self.arguments if arguments is None else arguments),
        )


@dataclass(frozen=True, slots=True)
class ScriptedTurn:
    """One scripted assistant turn: tool calls, final text, or both."""

    calls: tuple[ScriptedCall, ...] = ()
    content: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "calls", tuple(self.calls))
        if not self.calls and not self.content.strip():
            raise ValueError("a scripted turn needs at least one call or some content")


class ScriptedClient:
    """A deterministic agent that replays a script, one turn per request."""

    agent_kind = "scripted"
    mode = "scripted"

    def __init__(self, turns: Iterable[ScriptedTurn]) -> None:
        self._turns = tuple(turns)
        if not self._turns:
            raise ValueError("a script needs at least one turn")
        self._index = 0

    @property
    def turns(self) -> tuple[ScriptedTurn, ...]:
        return self._turns

    @property
    def turn(self) -> int:
        return self._index

    def complete(self, request: LLMRequest) -> LLMResponse:
        if self._index >= len(self._turns):
            raise ScriptExhaustedError(
                f"scripted agent has no turn {self._index} "
                f"(the script has {len(self._turns)} turns)"
            )
        scripted = self._turns[self._index]
        turn = self._index
        self._index += 1
        last_result = _last_tool_result(request.messages)
        calls = tuple(
            call.to_tool_call(
                turn=turn,
                index=index,
                arguments=_resolve_arguments(call.arguments, last_result),
            )
            for index, call in enumerate(scripted.calls)
        )
        return LLMResponse(content=scripted.content, tool_calls=calls)


def _last_tool_result(messages: Iterable[Any]) -> str | None:
    for message in reversed(tuple(messages)):
        if getattr(message, "role", None) == "tool":
            return str(message.content)
    return None


def _resolve_arguments(
    arguments: Mapping[str, Any], last_result: str | None
) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    for key, value in arguments.items():
        if isinstance(value, str) and LAST_RESULT in value:
            if last_result is None:
                raise RuntimeFailure(
                    f"scripted argument {key!r} uses {LAST_RESULT} but no tool "
                    "result is available yet"
                )
            resolved[key] = value.replace(LAST_RESULT, last_result)
        else:
            resolved[key] = value
    return resolved


__all__ = [
    "LAST_RESULT",
    "ScriptedCall",
    "ScriptedClient",
    "ScriptedTurn",
]
