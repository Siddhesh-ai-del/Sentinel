"""Immutable value types shared by the registry, the tools and the executor.

``ToolCall`` is what the runtime proposes, ``ToolOutput`` is what a handler
produces, and ``ToolResult`` is the executor-stamped result the dispatcher
records as a provenance source. All three are frozen and defensive-copy their
mappings on construction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One proposed tool invocation, before any policy check."""

    call_id: str
    tool: str
    arguments: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.call_id, str) or not self.call_id:
            raise ValueError("call_id must be a non-empty string")
        if not isinstance(self.tool, str) or not self.tool:
            raise ValueError("tool must be a non-empty string")
        if not isinstance(self.arguments, Mapping):
            raise TypeError("arguments must be a mapping")
        object.__setattr__(self, "arguments", MappingProxyType(dict(self.arguments)))


@dataclass(frozen=True, slots=True)
class ToolOutput:
    """What a tool handler returns; the executor stamps the call identity."""

    content: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))


@dataclass(frozen=True, slots=True)
class ToolResult:
    """The typed result of one executed tool call."""

    call_id: str
    tool: str
    ok: bool
    content: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready record with a stable shape."""
        return {
            "call_id": self.call_id,
            "tool": self.tool,
            "ok": self.ok,
            "content": self.content,
            "data": dict(self.data),
        }
