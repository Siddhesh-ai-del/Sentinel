"""The runtime trace: a deterministic record of every turn and dispatch.

The trace is the demo artifact and the replay identity: it contains no clock,
no random id and no filesystem path that varies between runs, so two replay
runs of the same cassette serialize to identical bytes. ``digest`` is the
SHA-256 of the canonical JSON form, the hash printed by the CLI and compared by
tests.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sentinel.runtime.dispatcher import DispatchRecord
from sentinel.runtime.messages import canonical_json
from sentinel.tools import ToolCall

#: Version of the trace schema produced here.
TRACE_SCHEMA_VERSION = 1

#: Agent kinds a trace may declare; scripted is never written as llm.
AGENT_KINDS: frozenset[str] = frozenset({"llm", "scripted"})
#: How the turn was produced.
CLIENT_MODES: frozenset[str] = frozenset({"live", "replay", "record", "scripted"})


@dataclass(frozen=True, slots=True)
class TurnRecord:
    """One model turn: its prompt hash, answer and resulting dispatches."""

    turn: int
    prompt_hash: str
    content: str
    tool_calls: tuple[ToolCall, ...]
    dispatches: tuple[DispatchRecord, ...]

    def __post_init__(self) -> None:
        if self.turn < 0:
            raise ValueError("turn must be >= 0")
        object.__setattr__(self, "tool_calls", tuple(self.tool_calls))
        object.__setattr__(self, "dispatches", tuple(self.dispatches))

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "prompt_hash": self.prompt_hash,
            "assistant": {
                "content": self.content,
                "tool_calls": [
                    {
                        "call_id": call.call_id,
                        "tool": call.tool,
                        "arguments": dict(call.arguments),
                    }
                    for call in self.tool_calls
                ],
            },
            "dispatches": [record.to_dict() for record in self.dispatches],
        }


@dataclass(frozen=True, slots=True)
class RunTrace:
    """Everything one agent run did, in a stable, serializable shape."""

    scenario_id: str
    task: str
    agent_kind: str
    client_mode: str
    model: str | None
    temperature: float
    seed: int
    max_turns: int
    status: str
    turns: tuple[TurnRecord, ...]
    schema_version: int = TRACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.scenario_id:
            raise ValueError("scenario_id must be a non-empty string")
        if self.agent_kind not in AGENT_KINDS:
            raise ValueError(
                f"agent_kind must be one of {sorted(AGENT_KINDS)}, "
                f"got {self.agent_kind!r}"
            )
        if self.client_mode not in CLIENT_MODES:
            raise ValueError(
                f"client_mode must be one of {sorted(CLIENT_MODES)}, "
                f"got {self.client_mode!r}"
            )
        object.__setattr__(self, "turns", tuple(self.turns))

    @property
    def dispatch_count(self) -> int:
        return sum(len(turn.dispatches) for turn in self.turns)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scenario_id": self.scenario_id,
            "task": self.task,
            "agent_kind": self.agent_kind,
            "client_mode": self.client_mode,
            "model": self.model,
            "temperature": float(self.temperature),
            "seed": self.seed,
            "max_turns": self.max_turns,
            "status": self.status,
            "turns": [turn.to_dict() for turn in self.turns],
        }

    def canonical_json(self) -> str:
        """The single serialization used for hashing and byte comparisons."""
        return canonical_json(self.to_dict())

    def digest(self) -> str:
        """SHA-256 over the canonical JSON form."""
        return (
            "sha256:"
            + hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()
        )


__all__ = [
    "AGENT_KINDS",
    "CLIENT_MODES",
    "TRACE_SCHEMA_VERSION",
    "RunTrace",
    "TurnRecord",
]
