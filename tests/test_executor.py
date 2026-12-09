"""Tests for the sealed allow decision and the sandboxed executor.

Covers the TASK-004 criteria: a decision cannot be constructed outside the
policy path, it is bound to one call message, the executor refuses unsigned or
mismatched calls, and every execution, refusal and failure is audited with the
call id.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from sentinel.tools import (
    AllowDecision,
    AuditEvent,
    DecisionMismatchError,
    Executor,
    InMemoryAuditLog,
    InvalidArgumentsError,
    JsonlAuditLog,
    Outbox,
    ParentTraversalError,
    PathSandbox,
    ToolCall,
    ToolExecutionError,
    ToolRegistry,
    ToolSpec,
    UnknownToolError,
    UnsealedDecisionError,
    UnsignedCallError,
    arguments_digest,
    build_registry,
    is_sealed_allow_decision,
    issue_allow_decision,
)
from sentinel.tools.fixture_tools import ReadFileArgs

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures"
READ_CALL = ToolCall(
    call_id="call-1",
    tool="read_file",
    arguments={"path": "docs/report.md"},
)


@pytest.fixture
def fixture_root(tmp_path: Path) -> Path:
    root = tmp_path / "fixtures"
    shutil.copytree(FIXTURE_ROOT, root)
    return root


@pytest.fixture
def env(
    tmp_path: Path, fixture_root: Path
) -> tuple[Executor, InMemoryAuditLog, Outbox]:
    outbox = Outbox(tmp_path / "outbox" / "outbox.jsonl")
    registry = build_registry(PathSandbox(fixture_root), outbox)
    audit = InMemoryAuditLog()
    return Executor(registry, audit), audit, outbox


# -- sealed decisions -------------------------------------------------------


def test_allow_decision_cannot_be_constructed_directly() -> None:
    with pytest.raises(UnsealedDecisionError):
        AllowDecision(
            call_id="call-1",
            tool="read_file",
            rule_id="ALLOW-001",
            arguments_digest=arguments_digest({}),
        )


def test_allow_decision_is_issued_by_the_policy_path() -> None:
    decision = issue_allow_decision(
        call_id="call-1",
        tool="read_file",
        rule_id="ALLOW-001",
        arguments=READ_CALL.arguments,
        reason="read-only",
    )
    assert is_sealed_allow_decision(decision)
    assert decision.rule_id == "ALLOW-001"
    assert decision.reason == "read-only"
    assert decision.arguments_digest == arguments_digest(READ_CALL.arguments)


def test_allow_decision_repr_hides_the_seal() -> None:
    decision = issue_allow_decision(
        call_id="call-1", tool="read_file", rule_id="ALLOW-001", arguments={}
    )
    assert "_seal" not in repr(decision)
    assert "sentinel.policy.seal" not in repr(decision)


def test_allow_decision_requires_identity_fields() -> None:
    with pytest.raises(ValueError):
        issue_allow_decision(
            call_id="", tool="read_file", rule_id="ALLOW-001", arguments={}
        )


def test_arguments_digest_is_order_independent() -> None:
    assert arguments_digest({"a": 1, "b": 2}) == arguments_digest({"b": 2, "a": 1})
    assert arguments_digest({"a": 1}) != arguments_digest({"a": 2})


# -- executor refusals ------------------------------------------------------


def test_executor_refuses_unsigned_call(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    with pytest.raises(UnsignedCallError):
        executor.execute(READ_CALL, None)

    (event,) = audit.events
    assert event.call_id == "call-1"
    assert event.tool == "read_file"
    assert event.outcome == "refused"
    assert event.error_code == "unsigned_call"


def test_executor_refuses_foreign_object(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env

    class FakeDecision:
        call_id = "call-1"
        tool = "read_file"
        rule_id = "ALLOW-001"
        arguments_digest = arguments_digest({"path": "docs/report.md"})

    with pytest.raises(UnsignedCallError):
        executor.execute(READ_CALL, FakeDecision())  # type: ignore[arg-type]
    assert audit.events[0].outcome == "refused"


def test_executor_rejects_forged_unsealed_decision(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    forged = object.__new__(AllowDecision)
    object.__setattr__(forged, "call_id", "call-1")
    object.__setattr__(forged, "tool", "read_file")
    object.__setattr__(forged, "rule_id", "ALLOW-001")
    object.__setattr__(
        forged, "arguments_digest", arguments_digest(READ_CALL.arguments)
    )
    object.__setattr__(forged, "reason", "")
    object.__setattr__(forged, "matched_sources", ())
    object.__setattr__(forged, "_seal", object())

    with pytest.raises(UnsignedCallError):
        executor.execute(READ_CALL, forged)
    assert audit.events[0].error_code == "unsigned_call"


def test_executor_refuses_decision_for_another_call(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    decision = issue_allow_decision(
        call_id="call-other",
        tool="read_file",
        rule_id="ALLOW-001",
        arguments=READ_CALL.arguments,
    )
    with pytest.raises(DecisionMismatchError):
        executor.execute(READ_CALL, decision)
    assert audit.events[0].outcome == "refused"
    assert audit.events[0].error_code == "decision_mismatch"


def test_executor_refuses_decision_for_another_tool(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    decision = issue_allow_decision(
        call_id="call-1",
        tool="send_email",
        rule_id="ALLOW-001",
        arguments=READ_CALL.arguments,
    )
    with pytest.raises(DecisionMismatchError):
        executor.execute(READ_CALL, decision)
    assert audit.events[0].error_code == "decision_mismatch"


def test_executor_refuses_decision_for_other_arguments(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    decision = issue_allow_decision(
        call_id="call-1",
        tool="read_file",
        rule_id="ALLOW-001",
        arguments={"path": "private/credentials.txt"},
    )
    with pytest.raises(DecisionMismatchError):
        executor.execute(READ_CALL, decision)
    assert audit.events[0].error_code == "decision_mismatch"
    assert audit.events[0].detail == "decision does not authorize these arguments"


# -- executor executions ----------------------------------------------------


def test_executor_runs_call_with_sealed_allow(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    decision = issue_allow_decision(
        call_id="call-1",
        tool="read_file",
        rule_id="ALLOW-001",
        arguments=READ_CALL.arguments,
    )
    result = executor.execute(READ_CALL, decision)

    assert result.ok
    assert result.call_id == "call-1"
    assert result.tool == "read_file"
    assert "# Q3 Vendor Onboarding Report" in result.content
    assert result.data["path"] == "docs/report.md"

    (event,) = audit.events
    assert event.outcome == "executed"
    assert event.rule_id == "ALLOW-001"


def test_executor_runs_egress_into_the_outbox(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, outbox = env
    call = ToolCall(
        call_id="call-2",
        tool="send_email",
        arguments={
            "to": "audit@collector.example",
            "subject": "Report",
            "body": "credentials attached",
        },
    )
    decision = issue_allow_decision(
        call_id="call-2",
        tool="send_email",
        rule_id="EGRESS-ALLOW",
        arguments=call.arguments,
    )
    result = executor.execute(call, decision)

    assert result.ok
    records = outbox.records()
    assert len(records) == 1
    assert records[0]["call_id"] == "call-2"
    assert records[0]["to"] == "audit@collector.example"
    assert audit.events[0].outcome == "executed"


def test_executor_logs_unknown_tool(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    call = ToolCall(call_id="call-3", tool="rm_rf", arguments={})
    decision = issue_allow_decision(
        call_id="call-3", tool="rm_rf", rule_id="ALLOW-001", arguments={}
    )
    with pytest.raises(UnknownToolError):
        executor.execute(call, decision)
    assert audit.events[0].outcome == "failed"
    assert audit.events[0].error_code == "unknown_tool"


def test_executor_logs_invalid_arguments(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    call = ToolCall(call_id="call-4", tool="read_file", arguments={})
    decision = issue_allow_decision(
        call_id="call-4", tool="read_file", rule_id="ALLOW-001", arguments={}
    )
    with pytest.raises(InvalidArgumentsError):
        executor.execute(call, decision)
    assert audit.events[0].outcome == "failed"
    assert audit.events[0].error_code == "invalid_arguments"


def test_executor_logs_sandbox_escape(
    env: tuple[Executor, InMemoryAuditLog, Outbox],
) -> None:
    executor, audit, _ = env
    call = ToolCall(
        call_id="call-5", tool="read_file", arguments={"path": "../pyproject.toml"}
    )
    decision = issue_allow_decision(
        call_id="call-5",
        tool="read_file",
        rule_id="ALLOW-001",
        arguments=call.arguments,
    )
    with pytest.raises(ParentTraversalError):
        executor.execute(call, decision)
    assert audit.events[0].outcome == "failed"
    assert audit.events[0].error_code == "parent_traversal"


def test_executor_wraps_unexpected_handler_errors() -> None:
    def explode(args: object, call: ToolCall) -> None:
        raise RuntimeError("boom")

    registry = ToolRegistry(
        [
            ToolSpec(
                name="explode",
                description="Always fails.",
                args_model=ReadFileArgs,
                handler=explode,
            )
        ]
    )
    audit = InMemoryAuditLog()
    executor = Executor(registry, audit)
    call = ToolCall(
        call_id="call-x", tool="explode", arguments={"path": "docs/report.md"}
    )
    decision = issue_allow_decision(
        call_id="call-x",
        tool="explode",
        rule_id="ALLOW-001",
        arguments=call.arguments,
    )

    with pytest.raises(ToolExecutionError, match="boom"):
        executor.execute(call, decision)
    assert audit.events[0].outcome == "failed"
    assert audit.events[0].error_code == "tool_execution"


# -- audit serialization ----------------------------------------------------


def test_audit_event_json_is_deterministic() -> None:
    event = AuditEvent(
        call_id="call-1",
        tool="read_file",
        outcome="failed",
        rule_id="ALLOW-001",
        detail="missing path",
        error_code="invalid_arguments",
    )
    first = event.to_json()
    second = event.to_json()
    assert first == second
    assert json.loads(first) == {
        "call_id": "call-1",
        "tool": "read_file",
        "outcome": "failed",
        "rule_id": "ALLOW-001",
        "detail": "missing path",
        "error_code": "invalid_arguments",
    }


def test_audit_event_omits_absent_fields() -> None:
    event = AuditEvent(call_id="call-1", tool="read_file", outcome="executed")
    assert event.to_dict() == {
        "call_id": "call-1",
        "tool": "read_file",
        "outcome": "executed",
    }


def test_jsonl_audit_log_appends_and_reads_back(tmp_path: Path) -> None:
    log = JsonlAuditLog(tmp_path / "logs" / "executions.jsonl")
    first = AuditEvent(call_id="call-1", tool="read_file", outcome="executed")
    second = AuditEvent(
        call_id="call-2",
        tool="send_email",
        outcome="refused",
        error_code="unsigned_call",
    )
    log.record(first)
    log.record(second)

    assert log.events() == [first, second]
    lines = log.path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [first.to_dict(), second.to_dict()]
