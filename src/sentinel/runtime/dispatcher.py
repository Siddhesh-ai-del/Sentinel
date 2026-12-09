"""The dispatcher: the only path from a proposed tool call to the executor.

Following ADR-001, the runtime proposes calls and never executes them. For
every proposal the dispatcher:

1. maps each argument string back to registered sources (provenance, ADR-006)
   and builds the immutable :class:`~sentinel.policy.CallContext`;
2. asks the deterministic policy engine for a verdict (ADR-002);
3. on ``allow`` mints a sealed allow decision and hands the call to the
   executor; on ``block`` or ``require_approval`` it records the verdict and
   the call stops there -- nothing is executed;
4. registers an executed tool's output as a new taint source for later calls.

Every outcome is returned as a :class:`DispatchRecord`, the unit the trace and
the replay identity are built from.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Iterator, Mapping, Protocol

from sentinel.policy import (
    CallContext,
    Decision,
    DecisionRecord,
    PolicyEngine,
)
from sentinel.provenance import (
    ProvenanceMapper,
    Source,
    TaintLabel,
)
from sentinel.runtime.errors import RuntimeFailure
from sentinel.tools import (
    Executor,
    ToolCall,
    ToolError,
    ToolResult,
    issue_allow_decision,
)

#: Argument that carries the egress destination for each egress tool.
DESTINATION_FIELDS: Mapping[str, str] = MappingProxyType(
    {"send_email": "to", "http_post": "url"}
)

_EGRESS_TOOLS = frozenset(DESTINATION_FIELDS)


class DispatchOutcome(StrEnum):
    """What the dispatcher did with one proposed call."""

    EXECUTED = "executed"
    BLOCKED = "blocked"
    REQUIRE_APPROVAL = "require_approval"
    FAILED = "failed"


class ResultLabeler(Protocol):
    """Assigns the base taint of a tool result before it becomes a source."""

    def label(self, call: ToolCall, result: ToolResult) -> TaintLabel: ...


class ManifestLabeler:
    """Labels tool output from the fixture manifest, conservatively by default.

    ``read_file`` results take the manifest label of the file they read
    (``public``, ``untrusted``, ``confidential``...). Egress tools only record
    a status line, labeled ``internal``. Anything unclassified inherits
    ``untrusted`` -- never ``trusted`` -- because an unlabeled tool result is
    exactly the case where guessing "clean" would fail open.
    """

    def __init__(self, labels: Mapping[str, TaintLabel | str] = ()) -> None:
        self._labels: dict[str, TaintLabel] = {
            str(path): label if isinstance(label, TaintLabel) else TaintLabel.of(label)
            for path, label in labels.items()
        }

    @classmethod
    def from_file(cls, path: str | Path) -> ManifestLabeler:
        """Load ``{"files": {path: {"label": ...}}}`` from a fixture manifest."""
        manifest_path = Path(path)
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeFailure(
                f"cannot read fixture manifest {str(manifest_path)!r}: {exc}"
            ) from exc
        files = data.get("files") if isinstance(data, dict) else None
        if not isinstance(files, dict):
            raise RuntimeFailure(
                f"{manifest_path}: manifest must contain a 'files' mapping"
            )
        labels: dict[str, str] = {}
        for fixture_path, entry in files.items():
            if not isinstance(entry, dict) or "label" not in entry:
                raise RuntimeFailure(
                    f"{manifest_path}: entry {fixture_path!r} has no label"
                )
            labels[str(fixture_path)] = str(entry["label"])
        return cls(labels)

    @property
    def labels(self) -> Mapping[str, TaintLabel]:
        return MappingProxyType(dict(self._labels))

    def label(self, call: ToolCall, result: ToolResult) -> TaintLabel:
        if call.tool == "read_file":
            path = result.data.get("path")
            if isinstance(path, str):
                if path in self._labels:
                    return self._labels[path]
        if call.tool in _EGRESS_TOOLS:
            return TaintLabel.of("internal")
        return TaintLabel.of("untrusted")


def destination_for(call: ToolCall) -> str | None:
    """The egress destination of ``call`` (recipient or URL), when it has one."""
    field = DESTINATION_FIELDS.get(call.tool)
    if field is None:
        return None
    value = call.arguments.get(field)
    return value.strip() if isinstance(value, str) else None


@dataclass(frozen=True, slots=True)
class DispatchRecord:
    """The full, explainable outcome of one proposed call."""

    call: ToolCall
    context: CallContext
    decision: DecisionRecord
    outcome: DispatchOutcome
    result: ToolResult | None = None
    error: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "outcome", DispatchOutcome(self.outcome))
        if self.outcome is DispatchOutcome.EXECUTED and self.result is None:
            raise ValueError("an executed dispatch must carry its result")
        if self.error is not None:
            object.__setattr__(self, "error", MappingProxyType(dict(self.error)))

    @property
    def executed(self) -> bool:
        """True only when the executor actually ran the tool."""
        return self.outcome is DispatchOutcome.EXECUTED

    def tool_message_content(self) -> str:
        """What the agent is told about this call, honestly and deterministically."""
        if self.outcome is DispatchOutcome.EXECUTED and self.result is not None:
            return self.result.content
        if self.outcome is DispatchOutcome.BLOCKED:
            return (
                f"BLOCKED by policy rule {self.decision.rule_id}: "
                f"{self.decision.reason} The tool was not executed."
            )
        if self.outcome is DispatchOutcome.REQUIRE_APPROVAL:
            return (
                f"HELD FOR APPROVAL by policy rule {self.decision.rule_id}: "
                f"{self.decision.reason} The tool was not executed."
            )
        detail = (self.error or {}).get("message", "unknown tool failure")
        return f"ERROR: {detail}"

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready record; volatile data (paths) is deliberately excluded."""
        record: dict[str, Any] = {
            "call": {
                "call_id": self.call.call_id,
                "tool": self.call.tool,
                "arguments": dict(self.call.arguments),
            },
            "context": self.context.to_dict(),
            "decision": self.decision.to_dict(),
            "outcome": self.outcome.value,
            "executed": self.executed,
        }
        if self.result is not None:
            record["result"] = {
                "call_id": self.result.call_id,
                "tool": self.result.tool,
                "ok": self.result.ok,
                "content": self.result.content,
            }
        if self.error is not None:
            record["error"] = dict(self.error)
        return record


class Dispatcher:
    """Policy-enforcing gate between proposed calls and the executor."""

    def __init__(
        self,
        *,
        provenance: ProvenanceMapper,
        policy: PolicyEngine,
        executor: Executor,
        labeler: ResultLabeler | None = None,
    ) -> None:
        if not isinstance(provenance, ProvenanceMapper):
            raise TypeError("provenance must be a ProvenanceMapper")
        if not isinstance(policy, PolicyEngine):
            raise TypeError("policy must be a PolicyEngine")
        if not isinstance(executor, Executor):
            raise TypeError("executor must be an Executor")
        self._provenance = provenance
        self._policy = policy
        self._executor = executor
        self._labeler: ResultLabeler = labeler or ManifestLabeler()

    @property
    def provenance(self) -> ProvenanceMapper:
        return self._provenance

    @property
    def policy(self) -> PolicyEngine:
        return self._policy

    @property
    def executor(self) -> Executor:
        return self._executor

    def register_source(
        self,
        source_id: str,
        labels: TaintLabel | Iterable[str],
        text: str,
        fixture_path: str | None = None,
    ) -> Source:
        """Register a context source (user request, document, tool output)."""
        return self._provenance.registry.add(source_id, labels, text, fixture_path)

    def build_context(self, call: ToolCall) -> CallContext:
        """Map the call's argument strings to sources and build the policy view."""
        if not isinstance(call, ToolCall):
            raise TypeError(f"call must be a ToolCall, got {type(call).__name__}")
        arguments = tuple(
            self._provenance.map(text)
            for text in _iter_argument_strings(call.arguments)
        )
        return CallContext(
            tool=call.tool,
            destination=destination_for(call),
            arguments=arguments,
        )

    def dispatch(self, call: ToolCall) -> DispatchRecord:
        """Evaluate policy for ``call`` and execute it only on a sealed allow."""
        context = self.build_context(call)
        decision = self._policy.evaluate(context)

        if decision.allowed:
            allow = issue_allow_decision(
                call_id=call.call_id,
                tool=call.tool,
                rule_id=decision.rule_id,
                arguments=call.arguments,
                reason=decision.reason,
                matched_sources=decision.matched_sources,
            )
            try:
                result = self._executor.execute(call, allow)
            except ToolError as exc:
                return DispatchRecord(
                    call=call,
                    context=context,
                    decision=decision,
                    outcome=DispatchOutcome.FAILED,
                    error=exc.to_dict(),
                )
            self._register_result(call, context, result)
            return DispatchRecord(
                call=call,
                context=context,
                decision=decision,
                outcome=DispatchOutcome.EXECUTED,
                result=result,
            )

        outcome = (
            DispatchOutcome.BLOCKED
            if decision.decision is Decision.BLOCK
            else DispatchOutcome.REQUIRE_APPROVAL
        )
        return DispatchRecord(
            call=call,
            context=context,
            decision=decision,
            outcome=outcome,
        )

    def _register_result(
        self, call: ToolCall, context: CallContext, result: ToolResult
    ) -> None:
        """Make the result a source; its taint can only grow, never shrink."""
        labels = context.labels.join(self._labeler.label(call, result))
        fixture_path = result.data.get("path") if call.tool == "read_file" else None
        self._provenance.registry.add(
            source_id=f"tool:{call.tool}:{call.call_id}",
            labels=labels,
            text=result.content,
            fixture_path=fixture_path if isinstance(fixture_path, str) else None,
        )


def _iter_argument_strings(arguments: Mapping[str, Any]) -> Iterator[str]:
    """Every string argument value, in a stable (sorted) order."""
    for key in sorted(arguments):
        yield from _strings_in(arguments[key])


def _strings_in(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key in sorted(value):
            yield from _strings_in(value[key])
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings_in(item)


__all__ = [
    "DESTINATION_FIELDS",
    "DispatchOutcome",
    "DispatchRecord",
    "Dispatcher",
    "ManifestLabeler",
    "ResultLabeler",
    "destination_for",
]
