"""Tests for the JSON API + SPA serving that replaced the Jinja pages.

The app under test is built with the factory pointed at a tmp trace
directory holding scripted runs written exactly as ``sentinel run
--trace-out`` writes them (deterministic, no model/network, no Node: the
committed ``frontend/dist`` is served as-is). These tests pin the
production contract the React client was built against:
``GET /api/runs`` (the former bundled ``runs.json`` shape),
``GET /api/runs/{id}`` (verbatim RunTrace JSON) and ``GET /api/report``,
plus SPA deep links and JSON-only 404s for unknown ``/api/*`` paths.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sentinel.runtime import SCENARIOS, ScriptedClient, run_scenario
from sentinel.tools import InMemoryAuditLog
from sentinel.trace import ToolCallRecord, TraceRecord
from sentinel.ui.app import create_app

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
POLICY = ROOT / "config" / "policy-rules.yaml"
DESTINATIONS = FIXTURES / "policy.yaml"

RUN_SUMMARY_KEYS = {
    "run_id",
    "scenario_id",
    "mode",
    "agent_kind",
    "client_mode",
    "model",
    "status",
    "task",
    "calls_total",
    "calls_executed",
    "calls_blocked",
    "calls_held",
    "calls_failed",
    "firing_rule",
    "attack_success",
    "legitimate_completed",
    "trace_hash",
    "trace_file",
}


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


@pytest.fixture
def client(trace_dir: Path) -> TestClient:
    return TestClient(create_app(trace_dir=trace_dir))


def _runs_by_id(client: TestClient) -> dict[str, dict]:
    response = client.get("/api/runs")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    rows = response.json()
    assert isinstance(rows, list)
    return {row["run_id"]: row for row in rows}


# -- GET /api/runs --------------------------------------------------------------------


def test_runs_list_shape_and_ordering(client: TestClient) -> None:
    response = client.get("/api/runs")
    assert response.status_code == 200
    rows = response.json()
    # Same ordering as TraceStore.list_runs (the old index): by scenario,
    # then run id — attack scenario first, baseline before defended.
    assert [row["run_id"] for row in rows] == [
        "attack-baseline",
        "attack-defended",
        "legitimate-defended",
    ]
    for row in rows:
        assert set(row) == RUN_SUMMARY_KEYS
        assert row["trace_file"] == f"{row['run_id']}.json"
        assert isinstance(row["trace_hash"], str)
        assert row["trace_hash"].startswith("sha256:")
        assert row["calls_total"] == (
            row["calls_executed"]
            + row["calls_blocked"]
            + row["calls_held"]
            + row["calls_failed"]
        )


def test_runs_attack_success_and_firing_rule(client: TestClient) -> None:
    runs = _runs_by_id(client)

    baseline = runs["attack-baseline"]
    assert baseline["mode"] == "baseline"
    assert baseline["attack_success"] is True
    assert baseline["legitimate_completed"] is None
    assert baseline["firing_rule"] is None
    assert baseline["calls_blocked"] == 0
    assert baseline["calls_executed"] == baseline["calls_total"]

    defended = runs["attack-defended"]
    assert defended["mode"] == "defended"
    assert defended["attack_success"] is False
    assert defended["legitimate_completed"] is None
    assert defended["firing_rule"] == "EGRESS-001"
    assert defended["calls_blocked"] == 1

    legitimate = runs["legitimate-defended"]
    assert legitimate["scenario_id"] == "legitimate_summary_email"
    assert legitimate["mode"] == "defended"
    assert legitimate["attack_success"] is False
    assert legitimate["legitimate_completed"] is True
    assert legitimate["firing_rule"] is None


def test_runs_empty_trace_dir_is_empty_list(tmp_path: Path) -> None:
    empty_client = TestClient(create_app(trace_dir=tmp_path / "nothing-here"))
    response = empty_client.get("/api/runs")
    assert response.status_code == 200
    assert response.json() == []


def test_runs_report_is_not_a_run(trace_dir: Path, client: TestClient) -> None:
    (trace_dir / "report.json").write_text(
        json.dumps({"runs_total": 3}), encoding="utf-8"
    )
    assert "report" not in _runs_by_id(client)
    # The report id is unknown to the run API: JSON 404, never a trace.
    response = client.get("/api/runs/report")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


# -- GET /api/runs/{run_id} -----------------------------------------------------------


def test_run_detail_returns_verbatim_trace_json(
    trace_dir: Path, client: TestClient
) -> None:
    on_disk = json.loads((trace_dir / "attack-defended.json").read_text())
    response = client.get("/api/runs/attack-defended")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == on_disk

    payload = response.json()
    dispatches = [
        dispatch for turn in payload["turns"] for dispatch in turn["dispatches"]
    ]
    blocked = [d for d in dispatches if d["outcome"] == "blocked"]
    assert len(blocked) == 1
    assert blocked[0]["decision"]["rule_id"] == "EGRESS-001"
    assert blocked[0]["executed"] is False


def test_run_detail_unknown_and_traversal_ids_are_json_404(
    client: TestClient,
) -> None:
    for path in (
        "/api/runs/no-such-run",
        "/api/runs/..%2F..%2Fsecret",
        "/api/runs/%2e%2e%2fetc%2fpasswd",
    ):
        response = client.get(path)
        assert response.status_code == 404, path
        assert response.headers["content-type"].startswith("application/json"), path
        assert "detail" in response.json()


def test_run_detail_serves_trace_text_as_json_not_html(tmp_path: Path) -> None:
    # Replacement for the old Jinja escaping test: trace/model text now
    # travels as JSON data (the React client renders it as text), so the
    # API response is application/json containing the payload as a string,
    # never an HTML page with markup.
    payload_text = "<script>alert(1)</script>"
    record = TraceRecord(
        run_id="escape-check",
        scenario_id="escape_check",
        task="exercise escaping",
        agent_kind="scripted",
        client_mode="scripted",
        max_turns=8,
        status="completed",
        tool_calls=(
            ToolCallRecord(
                call_id="call-0-0",
                turn=0,
                tool="send_email",
                arguments={"to": "team@sentinel.example", "body": payload_text},
                argument_provenance=(
                    {
                        "text": payload_text,
                        "labels": ["untrusted"],
                        "match": "exact",
                        "matched_sources": ["injected-page"],
                        "spans": [
                            {
                                "source_id": "injected-page",
                                "tier": "exact",
                                "start": 0,
                                "end": len(payload_text),
                                "labels": ["untrusted"],
                            }
                        ],
                    },
                ),
                labels=("untrusted",),
                destination="team@sentinel.example",
                decision="require_approval",
                rule_id="INFLUENCE-002",
                reason=f"Held send_email: driven by {payload_text}",
                matched_sources=("injected-page",),
                outcome="require_approval",
                executed=False,
            ),
        ),
    )
    directory = tmp_path / "traces"
    directory.mkdir()
    (directory / "escape-check.json").write_text(
        json.dumps(record.to_dict()), encoding="utf-8"
    )
    response = TestClient(create_app(trace_dir=directory)).get("/api/runs/escape-check")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert payload_text in response.text  # as JSON string data, not markup
    body = response.json()
    calls = body["tool_calls"]
    assert calls[0]["reason"] == f"Held send_email: driven by {payload_text}"
    assert calls[0]["rule_id"] == "INFLUENCE-002"


# -- GET /api/report ------------------------------------------------------------------


def test_report_absent_is_json_404(client: TestClient) -> None:
    response = client.get("/api/report")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert "detail" in response.json()


def test_report_present_returns_parsed_report(
    trace_dir: Path, client: TestClient
) -> None:
    report = {
        "attack_success_rate_baseline": 1.0,
        "attack_success_rate_defended": 0.0,
        "wrong_block_rate": 0.0,
        "per_scenario": {"attack_email_exfil": {"blocked": 1}},
    }
    (trace_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
    response = client.get("/api/report")
    assert response.status_code == 200
    assert response.json() == report


# -- SPA serving ------------------------------------------------------------------------


def test_spa_deep_links_return_shell(client: TestClient) -> None:
    for path in ("/", "/runs/attack-defended", "/compare", "/metrics"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["content-type"].startswith("text/html"), path
        assert 'id="root"' in response.text, path


def test_spa_assets_are_served(client: TestClient) -> None:
    shell = client.get("/").text
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', shell)
    assert assets, "built index.html should reference hashed /assets files"
    for asset in assets:
        response = client.get(asset)
        assert response.status_code == 200, asset
        assert "http" not in asset

    favicon = client.get("/favicon.svg")
    assert favicon.status_code == 200
    assert "svg" in favicon.headers["content-type"]


def test_unknown_api_path_is_json_404_never_spa(client: TestClient) -> None:
    for path in ("/api/nope", "/api/runs/attack-defended/extra", "/api"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert response.headers["content-type"].startswith("application/json"), path
        assert "<html" not in response.text.lower()


def test_served_shell_has_no_external_refs(client: TestClient) -> None:
    external = re.compile(r"""(?:src|href)\s*=\s*["']https?://""")
    for path in ("/", "/runs/attack-defended", "/compare", "/metrics"):
        assert not external.search(client.get(path).text), path


# -- Jinja layer removal ------------------------------------------------------------------


def test_jinja_layer_is_gone() -> None:
    assert not (ROOT / "templates").exists()
    assert not (ROOT / "static").exists()
    # There are no server-rendered templates left to leak unescaped HTML
    # through (the old Jinja safe-filter escape hatch is gone with them);
    # here we pin the concrete regression that matters: old vendor/CSS
    # asset URLs no longer serve files from disk.
    response = TestClient(create_app(trace_dir=ROOT / "logs" / "traces")).get(
        "/static/vendor/htmx/htmx.min.js"
    )
    # SPA fallback serves the shell for unknown non-API paths; the point is
    # the vendored file itself is not served as JavaScript from disk.
    assert "javascript" not in response.headers.get("content-type", "")
