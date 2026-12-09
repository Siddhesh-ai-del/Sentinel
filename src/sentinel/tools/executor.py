"""The sandboxed executor: the only code that runs a tool.

Following ADR-001, the executor refuses any call that does not carry a sealed
:class:`~sentinel.tools.decisions.AllowDecision` issued by the dispatcher's
policy path. It also checks that the decision authorizes exactly this call id
and tool, validates the arguments against the registered schema, dispatches to
the handler, and records every attempt -- executed, refused or failed -- in the
audit log.
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

from pydantic import ValidationError

from sentinel.tools.audit import AuditEvent, AuditLog, JsonlAuditLog, Outcome
from sentinel.tools.decisions import (
    AllowDecision,
    arguments_digest,
    is_sealed_allow_decision,
)
from sentinel.tools.errors import (
    DecisionMismatchError,
    InvalidArgumentsError,
    ToolError,
    ToolExecutionError,
    UnsignedCallError,
)
from sentinel.tools.models import ToolCall, ToolResult
from sentinel.tools.outbox import Outbox, default_outbox_path
from sentinel.tools.registry import ToolRegistry, build_registry
from sentinel.tools.sandbox import PathSandbox

_DETAIL_LIMIT = 300


class Executor:
    """Runs one tool call after verifying its policy decision."""

    def __init__(self, registry: ToolRegistry, audit: AuditLog) -> None:
        self._registry = registry
        self._audit = audit

    @property
    def registry(self) -> ToolRegistry:
        return self._registry

    @property
    def audit(self) -> AuditLog:
        return self._audit

    def execute(self, call: ToolCall, decision: AllowDecision | None) -> ToolResult:
        """Authorize and run ``call``; log and raise a typed error otherwise."""
        if not is_sealed_allow_decision(decision):
            self._record(
                call,
                "refused",
                detail="call carries no sealed allow decision",
                error_code=UnsignedCallError.code,
            )
            raise UnsignedCallError(
                "tool calls must carry a sealed allow decision from the dispatcher",
                call_id=call.call_id,
            )
        decision = cast(AllowDecision, decision)

        if decision.call_id != call.call_id:
            self._record(
                call,
                "refused",
                rule_id=decision.rule_id,
                detail=f"decision is for call {decision.call_id!r}",
                error_code=DecisionMismatchError.code,
            )
            raise DecisionMismatchError(
                f"decision authorizes {decision.call_id!r}, not {call.call_id!r}",
                call_id=call.call_id,
            )
        if decision.tool != call.tool:
            self._record(
                call,
                "refused",
                rule_id=decision.rule_id,
                detail=f"decision is for tool {decision.tool!r}",
                error_code=DecisionMismatchError.code,
            )
            raise DecisionMismatchError(
                f"decision authorizes tool {decision.tool!r}, not {call.tool!r}",
                call_id=call.call_id,
            )
        if decision.arguments_digest != arguments_digest(call.arguments):
            self._record(
                call,
                "refused",
                rule_id=decision.rule_id,
                detail="decision does not authorize these arguments",
                error_code=DecisionMismatchError.code,
            )
            raise DecisionMismatchError(
                "decision was issued for different arguments",
                call_id=call.call_id,
            )

        try:
            spec = self._registry.get(call.tool)
        except ToolError as exc:
            self._record(
                call,
                "failed",
                rule_id=decision.rule_id,
                detail=str(exc),
                error_code=exc.code,
            )
            raise

        try:
            arguments = spec.args_model.model_validate(dict(call.arguments))
        except ValidationError as exc:
            self._record(
                call,
                "failed",
                rule_id=decision.rule_id,
                detail=str(exc),
                error_code=InvalidArgumentsError.code,
            )
            raise InvalidArgumentsError(
                f"invalid arguments for {call.tool!r}: {exc}", call_id=call.call_id
            ) from exc

        try:
            output = spec.handler(arguments, call)
        except ToolError as exc:
            self._record(
                call,
                "failed",
                rule_id=decision.rule_id,
                detail=str(exc),
                error_code=exc.code,
            )
            raise
        except Exception as exc:  # noqa: BLE001 - the boundary converts every tool bug
            self._record(
                call,
                "failed",
                rule_id=decision.rule_id,
                detail=f"{type(exc).__name__}: {exc}",
                error_code=ToolExecutionError.code,
            )
            raise ToolExecutionError(
                f"{call.tool!r} failed unexpectedly: {exc}", call_id=call.call_id
            ) from exc

        self._record(call, "executed", rule_id=decision.rule_id)
        return ToolResult(
            call_id=call.call_id,
            tool=call.tool,
            ok=True,
            content=output.content,
            data=output.data,
        )

    def _record(
        self,
        call: ToolCall,
        outcome: Outcome,
        *,
        rule_id: str | None = None,
        detail: str = "",
        error_code: str | None = None,
    ) -> None:
        self._audit.record(
            AuditEvent(
                call_id=call.call_id,
                tool=call.tool,
                outcome=outcome,
                rule_id=rule_id,
                detail=detail[:_DETAIL_LIMIT],
                error_code=error_code,
            )
        )


def build_executor(
    fixture_root: str | Path,
    *,
    outbox_path: str | Path | None = None,
    audit: AuditLog | None = None,
) -> Executor:
    """Wire the default sandbox, outbox, registry and audit log.

    Defaults put the outbox at ``<workspace>/outbox/outbox.jsonl`` and the
    audit log at ``<workspace>/logs/executions.jsonl`` next to the fixtures.
    """
    root = Path(fixture_root)
    outbox = Outbox(
        outbox_path if outbox_path is not None else default_outbox_path(root)
    )
    registry = build_registry(PathSandbox(root), outbox)
    log = (
        audit
        if audit is not None
        else JsonlAuditLog(root.parent / "logs" / "executions.jsonl")
    )
    return Executor(registry, log)
