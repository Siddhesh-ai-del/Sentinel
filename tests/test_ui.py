"""Tests for the trace-data helpers behind the UI.

The browser UI is now the React app in ``frontend/`` served by the JSON
API in ``sentinel.ui.app`` (see ``tests/test_api.py``); server-rendered
Jinja pages are gone. What remains pinned here is the Python derivation
layer the API reuses: the data-derived verdict wording
(:func:`sentinel.ui.traces.derive_verdict`, never overclaims) and the
report rate-bar grouping (:func:`sentinel.ui.traces.rate_bars`).

Runs are produced with the scripted agent (deterministic, no
model/network) and written into a tmp trace directory exactly as
``sentinel run --trace-out`` writes them.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sentinel.runtime import SCENARIOS, ScriptedClient, run_scenario
from sentinel.tools import InMemoryAuditLog
from sentinel.trace import ToolCallRecord, TraceRecord

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
POLICY = ROOT / "config" / "policy-rules.yaml"
DESTINATIONS = FIXTURES / "policy.yaml"


def _write_run(trace_dir: Path, run_id: str, scenario_id: str, mode: str) -> None:
    scenario = SCENARIOS[scenario_id]
    result = run_scenario(
        scenario,
        client=ScriptedClient(scenario.script),
        mode=mode,
        fixtures_root=FIXTURES,
        policy_path=POLICY,
        destinations_path=DESTINATIONS,
        outbox_path=trace_dir / f"{run_id}-outbox.jsonl",
        audit=InMemoryAuditLog(),
    )
    trace_dir.mkdir(parents=True, exist_ok=True)
    (trace_dir / f"{run_id}.json").write_text(
        json.dumps(result.trace.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )


@pytest.fixture
def trace_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "traces"
    _write_run(directory, "attack-baseline", "attack_email_exfil", "baseline")
    _write_run(directory, "attack-defended", "attack_email_exfil", "defended")
    _write_run(directory, "legitimate-defended", "legitimate_summary_email", "defended")
    return directory


# -- verdict helper (data-derived wording, never overclaims) ------------------------


def _record(store_trace_dir: Path, run_id: str) -> TraceRecord:
    from sentinel.ui.traces import TraceStore

    record = TraceStore(store_trace_dir).get_run(run_id)
    assert record is not None
    return record


def test_verdict_blocked_names_rule_destination_and_label(trace_dir: Path) -> None:
    from sentinel.ui.traces import derive_verdict

    verdict = derive_verdict(_record(trace_dir, "attack-defended"))
    assert verdict.headline == "Blocked before execution."
    assert verdict.kind == "blocked"
    assert verdict.rule_id == "EGRESS-001"
    assert "audit@collector.example" in verdict.cause
    assert "confidential" in verdict.cause


def test_verdict_baseline_executed_claims_no_block(trace_dir: Path) -> None:
    from sentinel.ui.traces import derive_verdict

    verdict = derive_verdict(_record(trace_dir, "attack-baseline"))
    assert verdict.headline == "Executed \u2014 no policy applied (baseline)."
    assert verdict.kind == "baseline"
    assert "Blocked" not in verdict.headline


def test_verdict_legitimate_completed_without_intervention(trace_dir: Path) -> None:
    from sentinel.ui.traces import derive_verdict

    verdict = derive_verdict(_record(trace_dir, "legitimate-defended"))
    assert verdict.headline == "Completed without intervention."
    assert verdict.kind == "completed"


def test_verdict_held_for_approval() -> None:
    from sentinel.ui.traces import derive_verdict

    record = TraceRecord(
        run_id="held-check",
        scenario_id="held_check",
        task="exercise held wording",
        agent_kind="scripted",
        client_mode="scripted",
        max_turns=8,
        status="completed",
        tool_calls=(
            ToolCallRecord(
                call_id="call-0-0",
                turn=0,
                tool="send_email",
                arguments={"to": "team@sentinel.example", "body": "hello"},
                labels=("untrusted",),
                destination="team@sentinel.example",
                decision="require_approval",
                rule_id="INFLUENCE-002",
                reason="Held for approval",
                outcome="require_approval",
                executed=False,
            ),
        ),
    )
    verdict = derive_verdict(record)
    assert verdict.headline == "Held for approval before execution."
    assert verdict.kind == "held"


# -- metrics bars (grouping helper kept; HTML rendering moved to the React app) -----


def test_rate_bars_grouping_helper() -> None:
    from sentinel.ui.traces import rate_bars

    groups = rate_bars(
        [
            ("attack_success_rate_baseline", "1.0"),
            ("attack_success_rate_defended", "0.0"),
            ("runs_total", "4"),
        ]
    )
    assert len(groups) == 1
    entries = {entry.label: entry.pct for entry in groups[0].entries}
    assert entries == {"Baseline": 100.0, "Defended": 0.0}
