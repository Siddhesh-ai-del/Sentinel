"""Typed errors raised by the agent runtime, the dispatcher and replay.

Every error carries a stable ``code`` so traces, tests and the CLI can assert
on the failure class without parsing messages. A cassette miss in particular
is a first-class error: replay must fail loudly, never fall back to a model.
"""

from __future__ import annotations


class RuntimeFailure(Exception):
    """Base class for runtime, dispatcher and replay failures."""

    code = "runtime_error"

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready record for reports and logs."""
        return {"code": self.code, "message": str(self)}


class ToolCallParseError(RuntimeFailure):
    """The model produced a tool call that cannot be parsed safely."""

    code = "tool_call_parse"


class CassetteMissError(RuntimeFailure):
    """Replay was asked for a request the cassette does not contain.

    ``scenario_id``, ``turn`` and ``prompt_hash`` identify the missing key so a
    stale cassette is diagnosed, not silently re-recorded.
    """

    code = "cassette_miss"

    def __init__(
        self,
        message: str,
        *,
        scenario_id: str = "",
        turn: int = -1,
        prompt_hash: str = "",
    ) -> None:
        super().__init__(message)
        self.scenario_id = scenario_id
        self.turn = turn
        self.prompt_hash = prompt_hash


class CassetteFormatError(RuntimeFailure):
    """A cassette file is missing, malformed or of an unsupported version."""

    code = "cassette_format"


class ScriptExhaustedError(RuntimeFailure):
    """The scripted agent was asked for a turn beyond the end of its script."""

    code = "script_exhausted"


__all__ = [
    "CassetteFormatError",
    "CassetteMissError",
    "RuntimeFailure",
    "ScriptExhaustedError",
    "ToolCallParseError",
]
