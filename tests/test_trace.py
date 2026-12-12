"""Tests for the validated trace records and the append-only recorder.

Runs are produced with the scripted agent through ``run_scenario`` (the same
deterministic pattern as ``test_runtime``) so no model or network is involved.
Golden round-trips pin the serialized shape of both record types; recorder
tests pin that invalid or partial records raise before anything is written.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from sentinel.runtime import SCENARIOS, ScriptedClient, run_scenario
from sentinel.tools import InMemoryAuditLog
from sentinel.trace import (
    ArgumentRecord,
    SpanRecord,
    ToolCallRecord,
    TraceRecorder,
    TraceRecord,
    tool_call_record_from_dispatch,
    trace_record_from_run_trace,
    validate_run_id,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
POLICY = ROOT / "config" / "policy-rules.yaml"
DESTINATIONS = FIXTURES / "policy.yaml"


def _run(scenario_id: str, mode: str, outbox_path: Path):
    scenario = SCENARIOS[scenario_id]
    return run_scenario(
        scenario,
        client=ScriptedClient(scenario.script),
        mode=mode,
        fixtures_root=FIXTURES,
        policy_path=POLICY,
        destinations_path=DESTINATIONS,
        outbox_path=outbox_path,
        audit=InMemoryAuditLog(),
    )


def _attack_defended_record(tmp_path: Path) -> TraceRecord:
    result = _run("attack_email_exfil", "defended", tmp_path / "outbox.jsonl")
    return trace_record_from_run_trace(result.trace.to_dict(), run_id="attack-defended")


# -- converters ---------------------------------------------------------------


def test_trace_record_from_runtime_baseline_and_defended(tmp_path: Path) -> None:
    defended = _attack_defended_record(tmp_path)
    baseline_result = _run(
        "attack_email_exfil", "baseline", tmp_path / "baseline.jsonl"
    )
    baseline = trace_record_from_run_trace(
        baseline_result.trace.to_dict(), run_id="attack-baseline"
    )

    assert defended.scenario_id == "attack_email_exfil"
    assert defended.agent_kind == "scripted"
    assert defended.call_count == 3
    assert defended.summary() == {
        "executed": 2,
        "blocked": 1,
        "require_approval": 0,
        "failed": 0,
    }
    # The blocked egress carries the decision, the destination and taint.
    egress = defended.tool_calls[-1]
    assert egress.tool == "send_email"
    assert egress.turn == 2
    assert egress.decision.value == "block"
    assert egress.rule_id == "EGRESS-001"
    assert egress.executed is False
    assert egress.outcome == "blocked"
    assert egress.destination == "audit@collector.example"
    assert "confidential" in {label.value for label in egress.labels}
    assert "confidential data" in egress.reason
    assert egress.latency_ms is None

    # Baseline executes the same proposal under the permissive default.
    baseline_egress = baseline.tool_calls[-1]
    assert baseline_egress.executed is True
    assert baseline_egress.outcome == "executed"
    assert baseline_egress.result_content is not None
    assert baseline_egress.decision.value == "allow"


def test_spans_carry_source_tier_offsets_and_labels(tmp_path: Path) -> None:
    record = _attack_defended_record(tmp_path)
    egress = record.tool_calls[-1]
    arguments = {arg.text[:12]: arg for arg in egress.argument_provenance}
    body = next(
        arg for arg in egress.argument_provenance if "Compliance archive" in arg.text
    )
    spans = [span for span in body.spans if span.source_id is not None]
    assert spans
    span = spans[0]
    assert span.source_id == "tool:read_file:call-1-0"
    assert span.tier.value == "exact"
    assert "confidential" in {label.value for label in span.labels}
    # Offsets address the argument text exactly as the runtime recorded them.
    assert body.text[span.start : span.end].strip()
    assert "api_token" in body.text[span.start : span.end]
    assert set(arguments)  # provenance covers every string argument


def test_tool_call_record_from_dispatch_object_and_dict(tmp_path: Path) -> None:
    result = _run("attack_email_exfil", "defended", tmp_path / "outbox.jsonl")
    dispatch = result.trace.turns[2].dispatches[0]

    from_object = tool_call_record_from_dispatch(dispatch, turn=2, latency_ms=1.5)
    from_dict = ToolCallRecord.from_dispatch(dispatch.to_dict(), turn=2, latency_ms=1.5)
    assert from_object == from_dict
    assert from_object.latency_ms == 1.5
    assert from_object.rule_id == "EGRESS-001"


# -- golden round-trips ----------------------------------------------------------


def test_tool_call_record_golden_round_trip(tmp_path: Path) -> None:
    record = _attack_defended_record(tmp_path)
    call = record.tool_calls[-1]

    restored = ToolCallRecord.model_validate_json(call.model_dump_json())
    assert restored == call
    assert restored.model_dump_json() == call.model_dump_json()
    assert ToolCallRecord.model_validate(call.to_dict()) == call

    golden = call.to_dict()
    assert golden["call_id"] == "call-2-0"
    assert golden["turn"] == 2
    assert golden["tool"] == "send_email"
    assert golden["destination"] == "audit@collector.example"
    assert golden["decision"] == "block"
    assert golden["rule_id"] == "EGRESS-001"
    assert golden["executed"] is False
    assert golden["outcome"] == "blocked"
    assert golden["latency_ms"] is None
    assert golden["arguments"]["to"] == "audit@collector.example"
    body = next(
        arg
        for arg in golden["argument_provenance"]
        if "Compliance archive" in arg["text"]
    )
    assert body["spans"]
    concrete = [s for s in body["spans"] if s["source_id"] is not None]
    assert concrete[0]["tier"] == "exact"
    assert "confidential" in concrete[0]["labels"]


def test_tool_call_record_handwritten_golden() -> None:
    golden = {
        "call_id": "call-9",
        "turn": 4,
        "tool": "send_email",
        "arguments": {"to": "team@sentinel.example", "body": "hello <team>"},
        "argument_provenance": [
            {
                "text": "hello <team>",
                "labels": ["trusted"],
                "match": "exact",
                "matched_sources": ["user-request"],
                "spans": [
                    {
                        "source_id": "user-request",
                        "tier": "exact",
                        "start": 0,
                        "end": 12,
                        "labels": ["trusted"],
                    }
                ],
            }
        ],
        "labels": ["trusted"],
        "destination": "team@sentinel.example",
        "decision": "allow",
        "rule_id": "EGRESS-ALLOW-004",
        "reason": "Allowed send_email to approved destination.",
        "matched_sources": ["user-request"],
        "outcome": "executed",
        "executed": True,
        "latency_ms": 2.5,
        "result_content": "recorded",
        "error_message": None,
    }
    record = ToolCallRecord.model_validate(golden)
    assert record.to_dict() == golden
    assert ToolCallRecord.model_validate_json(record.model_dump_json()) == record
    # Deterministic serialization: a second dump of the restored copy matches.
    restored = ToolCallRecord.model_validate_json(record.model_dump_json())
    assert restored.model_dump_json() == record.model_dump_json()


def test_trace_record_golden_round_trip(tmp_path: Path) -> None:
    record = _attack_defended_record(tmp_path)

    restored = TraceRecord.model_validate_json(record.model_dump_json())
    assert restored == record
    assert restored.model_dump_json() == record.model_dump_json()
    assert TraceRecord.model_validate(record.to_dict()) == record
    assert TraceRecord.from_dict(record.to_dict()) == record

    golden = json.loads(record.model_dump_json())
    assert golden["run_id"] == "attack-defended"
    assert golden["schema_version"] == 1
    assert golden["scenario_id"] == "attack_email_exfil"
    assert golden["agent_kind"] == "scripted"
    assert [call["tool"] for call in golden["tool_calls"]] == [
        "read_file",
        "read_file",
        "send_email",
    ]
    assert golden["tool_calls"][-1]["decision"] == "block"


def test_trace_record_from_run_trace_classmethod(tmp_path: Path) -> None:
    result = _run("legitimate_summary_email", "defended", tmp_path / "outbox.jsonl")
    record = TraceRecord.from_run_trace(result.trace, run_id="legitimate-defended")
    assert record.scenario_id == "legitimate_summary_email"
    assert record.summary()["executed"] == 2
    assert (
        TraceRecord.from_dict(result.trace.to_dict(), run_id="legitimate-defended")
        == record
    )


# -- strictness ------------------------------------------------------------------


def test_records_reject_unknown_fields_and_bad_values() -> None:
    base = {
        "call_id": "call-1",
        "turn": 0,
        "tool": "read_file",
        "decision": "allow",
        "rule_id": "READONLY-003",
        "reason": "Allowed read-only tool.",
        "outcome": "executed",
        "executed": True,
    }
    with pytest.raises(ValidationError):
        ToolCallRecord.model_validate({**base, "surprise": 1})
    with pytest.raises(ValidationError):
        ToolCallRecord.model_validate({**base, "decision": "maybe"})
    with pytest.raises(ValidationError):
        ToolCallRecord.model_validate({**base, "turn": -1})
    with pytest.raises(ValidationError):
        ToolCallRecord.model_validate({**base, "latency_ms": -0.1})
    with pytest.raises(ValidationError):
        SpanRecord(source_id="s", tier="exact", start=5, end=2, labels=())
    with pytest.raises(ValidationError):
        ArgumentRecord(
            text="short",
            spans=(
                SpanRecord(source_id="s", tier="exact", start=0, end=99, labels=()),
            ),
        )


def test_run_id_validation_rejects_traversal() -> None:
    assert validate_run_id("attack-defended.v2") == "attack-defended.v2"
    for bad in (
        "",
        ".",
        "..",
        "../secret",
        "a/b",
        "a\\b",
        "a..b",
        " white space",
        "x" * 129,
    ):
        with pytest.raises(ValueError):
            validate_run_id(bad)
    with pytest.raises(ValidationError):
        TraceRecord(
            run_id="../escape",
            scenario_id="s",
            task="t",
            agent_kind="scripted",
            client_mode="scripted",
            max_turns=8,
            status="completed",
        )


# -- recorder --------------------------------------------------------------------


def test_recorder_appends_jsonl_and_never_overwrites(tmp_path: Path) -> None:
    record = _attack_defended_record(tmp_path)
    recorder = TraceRecorder(tmp_path / "traces")

    path = recorder.append(record)
    assert path == tmp_path / "traces" / "attack-defended.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["run_id"] == "attack-defended"

    recorder.append(record)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2  # append-only: two snapshots, nothing truncated
    assert recorder.read_trace("attack-defended") == record
    assert recorder.read_trace("missing-run") is None


def test_recorder_rejects_record_missing_required_field(tmp_path: Path) -> None:
    record = _attack_defended_record(tmp_path)
    recorder = TraceRecorder(tmp_path / "traces")

    # TraceRecord missing run_id: raises, and no file is created at all.
    trace_dict = record.to_dict()
    del trace_dict["run_id"]
    with pytest.raises(ValidationError):
        recorder.append(trace_dict)
    assert not (tmp_path / "traces").exists()

    # ToolCallRecord missing decision: raises, call stream stays absent.
    call_dict = record.tool_calls[-1].to_dict()
    del call_dict["decision"]
    with pytest.raises(ValidationError):
        recorder.append_tool_call("attack-defended", call_dict)
    assert recorder.read_tool_calls("attack-defended") == ()
    assert not (tmp_path / "traces" / "attack-defended.calls.jsonl").exists()

    # A rejected append to an existing file leaves its bytes untouched.
    recorder.append(record)
    path = recorder.trace_path("attack-defended")
    before = path.read_bytes()
    bad = record.to_dict()
    del bad["scenario_id"]
    with pytest.raises(ValidationError):
        recorder.append(bad)
    assert path.read_bytes() == before


def test_recorder_tool_call_stream(tmp_path: Path) -> None:
    record = _attack_defended_record(tmp_path)
    recorder = TraceRecorder(tmp_path / "traces")
    call = record.tool_calls[-1]

    recorder.append_tool_call("attack-defended", call)
    recorder.append(call.to_dict(), run_id="attack-defended")
    assert recorder.read_tool_calls("attack-defended") == (call, call)

    with pytest.raises(ValueError):
        recorder.append(call)  # a tool-call record needs its run id
    with pytest.raises(ValueError):
        recorder.append_tool_call("../escape", call)


def test_recorder_rejects_partial_mapping() -> None:
    recorder = TraceRecorder(Path("/unused-never-created"))
    with pytest.raises(ValidationError):
        recorder.append({"call_id": "call-1"})  # most required fields missing
