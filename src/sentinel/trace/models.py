"""Validated trace records for the trace store and the trace UI.

The runtime already emits a deterministic ``RunTrace`` dict (see
``sentinel.runtime.trace``); this module is the *store* schema layered on top
of it. :class:`ToolCallRecord` flattens one ``DispatchRecord`` dict -- call,
context, decision and outcome -- into a single validated record per tool
call, and :class:`TraceRecord` wraps the calls of one whole run.

The existing schemas are never changed or re-derived here: the ``from_*``
converters read the ``DispatchRecord.to_dict()`` / ``RunTrace.to_dict()``
shapes verbatim and only project them onto these field names. Unknown fields
are rejected (``extra="forbid"``, as in the policy DSL) so a partial or
drifted record fails loudly instead of being stored.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Literal, Mapping

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from sentinel.policy.decision import Decision
from sentinel.provenance.labels import TaintTag
from sentinel.provenance.mapping import MatchTier

__all__ = [
    "ArgumentRecord",
    "OUTCOMES",
    "SpanRecord",
    "ToolCallRecord",
    "TraceRecord",
    "TraceRecordError",
    "TRACE_RECORD_SCHEMA_VERSION",
    "tool_call_record_from_dispatch",
    "trace_record_from_run_trace",
    "validate_run_id",
]

#: Version of the trace-store schema defined here (distinct from the runtime
#: trace schema in ``sentinel.runtime.trace``).
TRACE_RECORD_SCHEMA_VERSION = 1

#: Dispatch outcomes a record may carry (mirrors ``DispatchOutcome`` values).
OUTCOMES = ("executed", "blocked", "require_approval", "failed")
Outcome = Literal["executed", "blocked", "require_approval", "failed"]

#: A run id becomes a file name, so it is restricted to a safe, portable set:
#: an alphanumeric first character followed by alphanumerics, dots, dashes or
#: underscores (total length at most 128). Slashes and ``..`` components can
#: never match, which is what confines recorder/UI file access to one dir.
_RUN_ID_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


class TraceRecordError(ValueError):
    """A source dict cannot be adapted into a trace record."""


def validate_run_id(run_id: str) -> str:
    """Return ``run_id`` if it is safe to use as a trace file id, else raise.

    Raises:
        ValueError: if the id is empty, too long, or contains characters
            outside ``[A-Za-z0-9._-]`` (which rules out path separators and
            traversal components such as ``..``).
    """
    if (
        not isinstance(run_id, str)
        or not _RUN_ID_RE.fullmatch(run_id)
        or ".." in run_id
    ):
        raise ValueError(
            f"invalid run id {run_id!r}: use 1-128 characters from "
            "[A-Za-z0-9._-] starting with an alphanumeric"
        )
    return run_id


class _StrictModel(BaseModel):
    """Base for every trace record: unknown fields are fatal, instances immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _non_empty(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


class SpanRecord(_StrictModel):
    """One argument span attributed to a source (or to inheritance)."""

    source_id: str | None = None
    tier: MatchTier
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    labels: tuple[TaintTag, ...] = ()

    @model_validator(mode="after")
    def _offsets_ordered(self) -> "SpanRecord":
        if self.end < self.start:
            raise ValueError(f"span end ({self.end}) must be >= start ({self.start})")
        return self

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class ArgumentRecord(_StrictModel):
    """The provenance of one tainted argument string."""

    text: str
    labels: tuple[TaintTag, ...] = ()
    match: MatchTier = MatchTier.INHERITED
    matched_sources: tuple[str, ...] = ()
    spans: tuple[SpanRecord, ...] = ()

    @model_validator(mode="after")
    def _spans_within_text(self) -> "ArgumentRecord":
        for span in self.spans:
            if span.end > len(self.text):
                raise ValueError(
                    f"span [{span.start}, {span.end}) exceeds argument text "
                    f"length {len(self.text)}"
                )
        return self

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class ToolCallRecord(_StrictModel):
    """One tool call in a run: what was proposed, how it was judged, what happened.

    ``arguments`` are the raw proposed arguments; ``argument_provenance``
    carries the tainted view of the same strings (labels and the spans that
    influenced them). ``latency_ms`` is ``None`` unless a caller timed the
    dispatch -- the runtime trace is deliberately clock-free, so converters
    leave it unset rather than inventing a number.
    """

    call_id: str
    turn: int = Field(ge=0)
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    argument_provenance: tuple[ArgumentRecord, ...] = ()
    labels: tuple[TaintTag, ...] = ()
    destination: str | None = None
    decision: Decision
    rule_id: str
    reason: str
    matched_sources: tuple[str, ...] = ()
    outcome: Outcome
    executed: bool
    latency_ms: float | None = Field(default=None, ge=0)
    result_content: str | None = None
    error_message: str | None = None

    @field_validator("call_id", "tool", "rule_id")
    @classmethod
    def _required_non_empty(cls, value: str) -> str:
        return _non_empty(value, "value")

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        turn: int = 0,
        latency_ms: float | None = None,
    ) -> "ToolCallRecord":
        """Build from a ``DispatchRecord.to_dict()`` mapping."""
        return tool_call_record_from_dispatch(data, turn=turn, latency_ms=latency_ms)

    @classmethod
    def from_dispatch(
        cls,
        dispatch: Any,
        *,
        turn: int = 0,
        latency_ms: float | None = None,
    ) -> "ToolCallRecord":
        """Build from a dispatch dict or a ``DispatchRecord`` instance."""
        return tool_call_record_from_dispatch(
            dispatch, turn=turn, latency_ms=latency_ms
        )


class TraceRecord(_StrictModel):
    """One agent run in the trace store: run metadata plus every tool call."""

    run_id: str
    schema_version: int = Field(default=TRACE_RECORD_SCHEMA_VERSION, ge=1)
    scenario_id: str
    task: str
    agent_kind: str
    client_mode: str
    model: str | None = None
    temperature: float = 0.0
    seed: int = 0
    max_turns: int
    status: str
    tool_calls: tuple[ToolCallRecord, ...] = ()

    @field_validator("run_id")
    @classmethod
    def _run_id_is_safe(cls, value: str) -> str:
        return validate_run_id(value)

    @field_validator("scenario_id", "agent_kind", "client_mode", "status")
    @classmethod
    def _metadata_non_empty(cls, value: str) -> str:
        return _non_empty(value, "value")

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    @property
    def call_count(self) -> int:
        return len(self.tool_calls)

    def summary(self) -> dict[str, int]:
        """Counts per dispatch outcome, mirroring ``RunResult.summary``."""
        counts = {outcome: 0 for outcome in OUTCOMES}
        for call in self.tool_calls:
            counts[call.outcome] += 1
        return counts

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, run_id: str | None = None
    ) -> "TraceRecord":
        """Build from a trace-store dict, or adapt a runtime ``RunTrace`` dict.

        A dict with ``tool_calls`` is validated as a :class:`TraceRecord`; a
        dict with ``turns`` is a runtime trace and needs ``run_id``.
        """
        if "tool_calls" in data:
            return cls.model_validate(data)
        if "turns" in data:
            if run_id is None:
                raise TraceRecordError(
                    "run_id is required to adapt a runtime RunTrace dict "
                    "(it carries no run id of its own)"
                )
            return trace_record_from_run_trace(data, run_id=run_id)
        raise TraceRecordError(
            "unrecognized trace dict: expected 'tool_calls' (TraceRecord) "
            "or 'turns' (runtime RunTrace)"
        )

    @classmethod
    def from_run_trace(cls, run_trace: Any, *, run_id: str) -> "TraceRecord":
        """Adapt a runtime ``RunTrace`` dict (or instance) into a record."""
        return trace_record_from_run_trace(run_trace, run_id=run_id)


def _as_dict(value: Any, what: str) -> dict[str, Any]:
    """Return ``value`` as a plain dict: mappings pass through, records use ``to_dict``."""
    if isinstance(value, Mapping):
        return dict(value)
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        data = to_dict()
        if isinstance(data, Mapping):
            return dict(data)
    raise TraceRecordError(
        f"{what} must be a mapping or expose to_dict(), got {type(value).__name__}"
    )


def _error_message(error: Any) -> str | None:
    if isinstance(error, Mapping):
        message = error.get("message") or error.get("detail")
        if isinstance(message, str) and message:
            code = error.get("code")
            return f"{code}: {message}" if isinstance(code, str) and code else message
        return None
    if isinstance(error, str) and error:
        return error
    return None


def tool_call_record_from_dispatch(
    dispatch: Any,
    *,
    turn: int = 0,
    latency_ms: float | None = None,
) -> ToolCallRecord:
    """Project one ``DispatchRecord`` dict (shape of ``to_dict()``) onto a record.

    ``turn`` is not part of a dispatch dict -- it lives on the enclosing
    ``TurnRecord`` -- so the caller supplies it; trace adaptation does.
    """
    data = _as_dict(dispatch, "dispatch record")
    try:
        call = data["call"]
        context = data["context"]
        decision = data["decision"]
        outcome = data["outcome"]
        executed = data["executed"]
    except KeyError as exc:
        raise TraceRecordError(
            f"dispatch record is missing required key {exc}"
        ) from exc
    if (
        not isinstance(call, Mapping)
        or not isinstance(context, Mapping)
        or not isinstance(decision, Mapping)
    ):
        raise TraceRecordError(
            "dispatch record 'call', 'context' and 'decision' must be mappings"
        )

    provenance: list[ArgumentRecord] = []
    for entry in context.get("arguments") or ():
        if not isinstance(entry, Mapping):
            raise TraceRecordError(
                "context argument provenance entries must be mappings"
            )
        spans = []
        for span in entry.get("spans") or ():
            if not isinstance(span, Mapping):
                raise TraceRecordError("provenance spans must be mappings")
            spans.append(
                SpanRecord(
                    source_id=span.get("source_id"),
                    tier=span.get("tier"),
                    start=span.get("start"),
                    end=span.get("end"),
                    labels=tuple(span.get("labels") or ()),
                )
            )
        provenance.append(
            ArgumentRecord(
                text=entry.get("text", ""),
                labels=tuple(entry.get("labels") or ()),
                match=entry.get("match", MatchTier.INHERITED),
                matched_sources=tuple(entry.get("matched_sources") or ()),
                spans=tuple(spans),
            )
        )

    result = data.get("result")
    result_content = result.get("content") if isinstance(result, Mapping) else None
    try:
        return ToolCallRecord(
            call_id=call.get("call_id"),
            turn=int(turn),
            tool=call.get("tool"),
            arguments=copy.deepcopy(dict(call.get("arguments") or {})),
            argument_provenance=tuple(provenance),
            labels=tuple(context.get("labels") or ()),
            destination=context.get("destination"),
            decision=decision.get("decision"),
            rule_id=decision.get("rule_id"),
            reason=decision.get("reason", ""),
            matched_sources=tuple(decision.get("matched_sources") or ()),
            outcome=outcome,
            executed=bool(executed),
            latency_ms=latency_ms,
            result_content=result_content if isinstance(result_content, str) else None,
            error_message=_error_message(data.get("error")),
        )
    except (ValidationError, TypeError, ValueError) as exc:
        raise TraceRecordError(
            f"dispatch record does not form a valid tool call record: {exc}"
        ) from exc


def trace_record_from_run_trace(run_trace: Any, *, run_id: str) -> TraceRecord:
    """Adapt a runtime ``RunTrace`` dict (shape of ``to_dict()``) into a record.

    The run id is supplied by the caller (the runtime trace deliberately has
    none); latency stays unset because runtime traces carry no timing.
    """
    data = _as_dict(run_trace, "run trace")
    try:
        scenario_id = data["scenario_id"]
        task = data["task"]
        agent_kind = data["agent_kind"]
        client_mode = data["client_mode"]
        max_turns = data["max_turns"]
        status = data["status"]
    except KeyError as exc:
        raise TraceRecordError(f"run trace is missing required key {exc}") from exc

    calls: list[ToolCallRecord] = []
    for index, turn_data in enumerate(data.get("turns") or ()):
        if not isinstance(turn_data, Mapping):
            raise TraceRecordError("run trace turns must be mappings")
        turn_no = turn_data.get("turn", index)
        for dispatch in turn_data.get("dispatches") or ():
            calls.append(tool_call_record_from_dispatch(dispatch, turn=int(turn_no)))

    schema_version = data.get("schema_version", TRACE_RECORD_SCHEMA_VERSION)
    return TraceRecord(
        run_id=validate_run_id(run_id),
        schema_version=int(schema_version),
        scenario_id=scenario_id,
        task=task,
        agent_kind=agent_kind,
        client_mode=client_mode,
        model=data.get("model"),
        temperature=float(data.get("temperature", 0.0)),
        seed=int(data.get("seed", 0)),
        max_turns=int(max_turns),
        status=status,
        tool_calls=tuple(calls),
    )
