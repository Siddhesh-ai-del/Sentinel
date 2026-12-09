"""Execution audit log: one deterministic JSON record per attempt.

Both executions and refusals are recorded, always with the call id, so the
trace can be reconciled with what the executor actually did. Events carry no
wall-clock timestamp (the trace layer owns time) and serialize with sorted
keys, which keeps logs diffable across runs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

Outcome = Literal["executed", "refused", "failed"]


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """One executor attempt: what was called, what happened and why."""

    call_id: str
    tool: str
    outcome: Outcome
    rule_id: str | None = None
    detail: str = ""
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready record; absent fields are omitted, not nulled."""
        record: dict[str, Any] = {
            "call_id": self.call_id,
            "tool": self.tool,
            "outcome": self.outcome,
        }
        if self.rule_id is not None:
            record["rule_id"] = self.rule_id
        if self.detail:
            record["detail"] = self.detail
        if self.error_code is not None:
            record["error_code"] = self.error_code
        return record

    def to_json(self) -> str:
        """One compact, deterministic line."""
        return json.dumps(
            self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )


@runtime_checkable
class AuditLog(Protocol):
    """Where the executor sends its events."""

    def record(self, event: AuditEvent) -> None: ...


class InMemoryAuditLog:
    """A deterministic in-memory log for tests and short-lived runs."""

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def record(self, event: AuditEvent) -> None:
        self._events.append(event)

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)


class JsonlAuditLog:
    """An append-only JSONL audit log on disk."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def record(self, event: AuditEvent) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(event.to_json() + "\n")

    def events(self) -> list[AuditEvent]:
        """Read the log back (empty when it does not exist yet)."""
        if not self._path.is_file():
            return []
        events: list[AuditEvent] = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            events.append(
                AuditEvent(
                    call_id=record["call_id"],
                    tool=record["tool"],
                    outcome=record["outcome"],
                    rule_id=record.get("rule_id"),
                    detail=record.get("detail", ""),
                    error_code=record.get("error_code"),
                )
            )
        return events
