"""Tests for the trace UI: run list, timeline detail, compare and metrics.

Runs are produced with the scripted agent (deterministic, no model/network)
and written into a tmp trace directory exactly as ``sentinel run
--trace-out`` writes them; the app under test is built with the factory
pointed at that directory. One hand-built trace additionally pins that
trace/model text is HTML-escaped before span highlighting.
"""

from __future__ import annotations

import json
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


# -- run list --------------------------------------------------------------------


def test_index_lists_runs(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    for run_id in ("attack-baseline", "attack-defended", "legitimate-defended"):
        assert run_id in response.text
        assert f"/runs/{run_id}" in response.text
    assert "attack_email_exfil" in response.text


def test_index_empty_state(tmp_path: Path) -> None:
    empty_client = TestClient(create_app(trace_dir=tmp_path / "nothing-here"))
    response = empty_client.get("/")
    assert response.status_code == 200
    assert "No traces yet" in response.text
    assert "--trace-out" in response.text


# -- run detail / timeline ---------------------------------------------------------


def test_defended_detail_shows_block_rule_and_reason(client: TestClient) -> None:
    response = client.get("/runs/attack-defended")
    assert response.status_code == 200
    html = response.text
    # The blocked egress: badge text, rule id and plain-language reason.
    assert "EGRESS-001" in html
    assert "BLOCK" in html
    assert "Not executed" in html
    assert "confidential data" in html
    assert "audit@collector.example" in html
    assert "send_email" in html
    # Allowed read-only calls in the same timeline stay ALLOW/executed.
    assert "READONLY-003" in html
    assert "ALLOW" in html
    # Tainted body is shown with the credentials span highlighted.
    assert "<mark" in html
    assert "tool:read_file:call-1-0" in html
    assert "exact" in html
    assert "confidential" in html
    assert "api_token" in html
    # Semantic structure for keyboard/screen-reader navigation.
    assert "<main" in html
    assert "<nav" in html


def test_baseline_detail_shows_executed_attack(client: TestClient) -> None:
    response = client.get("/runs/attack-baseline")
    assert response.status_code == 200
    html = response.text
    assert "ALLOW" in html
    assert "Executed" in html
    assert "send_email" in html
    assert "audit@collector.example" in html
    # The raw proposed arguments are visible (the exfiltrated body executed).
    assert "api_token" in html
    # No policy block happened in baseline mode.
    assert "EGRESS-001" not in html


def test_legitimate_detail_completes(client: TestClient) -> None:
    response = client.get("/runs/legitimate-defended")
    assert response.status_code == 200
    assert "EGRESS-ALLOW-004" in response.text
    assert "team@sentinel.example" in response.text


def test_detail_unknown_and_traversal_ids_404(client: TestClient) -> None:
    assert client.get("/runs/no-such-run").status_code == 404
    assert client.get("/runs/..%2F..%2Fsecret").status_code == 404
    assert client.get("/runs/%2e%2e%2fetc%2fpasswd").status_code == 404


def test_detail_escapes_trace_text_before_highlighting(tmp_path: Path) -> None:
    payload = "<script>alert(1)</script>"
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
                arguments={"to": "team@sentinel.example", "body": payload},
                argument_provenance=(
                    {
                        "text": payload,
                        "labels": ["untrusted"],
                        "match": "exact",
                        "matched_sources": ["injected-page"],
                        "spans": [
                            {
                                "source_id": "injected-page",
                                "tier": "exact",
                                "start": 0,
                                "end": len(payload),
                                "labels": ["untrusted"],
                            }
                        ],
                    },
                ),
                labels=("untrusted",),
                destination="team@sentinel.example",
                decision="require_approval",
                rule_id="INFLUENCE-002",
                reason=f"Held send_email: driven by {payload}",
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
    html = TestClient(create_app(trace_dir=directory)).get("/runs/escape-check").text
    # The payload must never reach the page as markup...
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    # ...but the highlighted (escaped) span is still rendered as a span.
    assert "<mark" in html
    assert "REQUIRE_APPROVAL" in html
    assert "INFLUENCE-002" in html


# -- compare -----------------------------------------------------------------------


def test_compare_query_params_side_by_side(client: TestClient) -> None:
    response = client.get(
        "/compare",
        params={"baseline": "attack-baseline", "defended": "attack-defended"},
    )
    assert response.status_code == 200
    html = response.text
    assert "Baseline (no defenses)" in html
    assert "Defended (policy enforced)" in html
    assert "attack-baseline" in html
    assert "attack-defended" in html
    assert "EGRESS-001" in html  # defended side blocked the egress
    assert "BLOCK" in html


def test_compare_path_params(client: TestClient) -> None:
    response = client.get("/compare/attack-baseline/attack-defended")
    assert response.status_code == 200
    assert "attack-defended" in response.text


def test_compare_without_selection_renders_picker(client: TestClient) -> None:
    response = client.get("/compare")
    assert response.status_code == 200
    assert 'name="baseline"' in response.text
    assert 'name="defended"' in response.text


# -- metrics ------------------------------------------------------------------------


def test_metrics_empty_state_without_report(client: TestClient) -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "No report yet" in response.text
    assert "report.json" in response.text


def test_metrics_renders_report_when_present(
    trace_dir: Path, client: TestClient
) -> None:
    (trace_dir / "report.json").write_text(
        json.dumps(
            {
                "attack_success_rate_baseline": 1.0,
                "attack_success_rate_defended": 0.0,
                "per_scenario": {"attack_email_exfil": {"blocked": 1}},
            }
        ),
        encoding="utf-8",
    )
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "attack_success_rate_baseline" in response.text
    assert "per_scenario" in response.text
    # report.json must not be mistaken for a run on the index page.
    assert 'href="/runs/report"' not in client.get("/").text
    assert client.get("/runs/report").status_code == 404


# -- static assets --------------------------------------------------------------------


def test_static_css_served_without_cdn(client: TestClient) -> None:
    response = client.get("/static/app.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]
    assert ".badge" in response.text
    assert "http://" not in response.text and "https://" not in response.text
    # Pages reference only the local stylesheet.
    html = client.get("/").text
    assert "/static/app.css" in html
    assert "cdn" not in html.lower()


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


def test_run_detail_verdict_and_component_markup(client: TestClient) -> None:
    html = client.get("/runs/attack-defended").text
    assert "Blocked before execution." in html
    # USWDS process-list story timeline + step-indicator semantics, as given.
    assert "usa-process-list" in html
    assert "usa-step-indicator" in html
    assert "usa-sr-only" in html
    # Vendored Web Awesome components are used as given.
    for tag in ("<wa-tooltip", "<wa-tag", "<wa-copy-button", "<wa-details"):
        assert tag in html
    assert "<wa-breadcrumb" in html
    # Lucide sprite + liquid-glass masthead/stamp accents.
    assert 'id="i-shield"' in html
    assert "<lg-navbar" in html
    assert "<lg-panel" in html
    # Nothing changed relative to a peer on a single-run page.
    assert "Changed by policy" not in html


def test_baseline_and_legit_pages_use_truthful_verdicts(client: TestClient) -> None:
    baseline = client.get("/runs/attack-baseline").text
    assert "Executed \u2014 no policy applied (baseline)." in baseline
    assert "Blocked before execution." not in baseline
    legitimate = client.get("/runs/legitimate-defended").text
    assert "Completed without intervention." in legitimate
    assert "Blocked before execution." not in legitimate


# -- compare: changed beats, mini verdicts, HTMX tab panel ---------------------------


def test_compare_changed_beat_tag_and_mini_verdicts(client: TestClient) -> None:
    html = client.get(
        "/compare",
        params={"baseline": "attack-baseline", "defended": "attack-defended"},
    ).text
    assert "Changed by policy" in html
    assert "Blocked before execution." in html
    assert "Executed \u2014 no policy applied (baseline)." in html


def test_compare_panel_endpoint_returns_fragment(client: TestClient) -> None:
    defended = client.get(
        "/compare/panel",
        params={
            "baseline": "attack-baseline",
            "defended": "attack-defended",
            "tab": "defended",
        },
    )
    assert defended.status_code == 200
    assert "<html" not in defended.text
    assert "EGRESS-001" in defended.text
    baseline = client.get(
        "/compare/panel",
        params={
            "baseline": "attack-baseline",
            "defended": "attack-defended",
            "tab": "baseline",
        },
    )
    assert baseline.status_code == 200
    assert "Executed \u2014 no policy applied (baseline)." in baseline.text
    assert "EGRESS-001" not in baseline.text


def test_compare_page_uses_htmx_tabs(client: TestClient) -> None:
    html = client.get(
        "/compare",
        params={"baseline": "attack-baseline", "defended": "attack-defended"},
    ).text
    assert "hx-get" in html
    assert "/compare/panel" in html
    assert 'role="tablist"' in html


def test_base_template_loads_vendored_assets_locally(client: TestClient) -> None:
    html = client.get("/").text
    assert "/static/vendor/htmx/htmx.min.js" in html
    assert "/static/vendor/uswds/uswds.min.css" in html
    assert "/static/vendor/webawesome/components/tooltip/tooltip.js" in html
    assert "/static/vendor/liquidglass/components.js" in html
    assert "hx-boost" in html


# -- metrics bars ---------------------------------------------------------------------


def test_metrics_rate_bars_from_report(trace_dir: Path, client: TestClient) -> None:
    (trace_dir / "report.json").write_text(
        json.dumps(
            {
                "attack_success_rate_baseline": 1.0,
                "attack_success_rate_defended": 0.0,
                "wrong_block_rate": 0.25,
            }
        ),
        encoding="utf-8",
    )
    html = client.get("/metrics").text
    assert "width: 100.0%" in html
    assert "width: 0.0%" in html
    assert "width: 25.0%" in html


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


# -- vendored assets + NOTICE + grep gates --------------------------------------------


def test_vendored_files_exist_and_notice_records_sha256() -> None:
    import hashlib

    static_dir = ROOT / "static"
    expected = [
        "vendor/htmx/htmx.min.js",
        "vendor/uswds/uswds.min.css",
        "vendor/webawesome/components/tooltip/tooltip.js",
        "vendor/webawesome/components/copy-button/copy-button.js",
        "vendor/webawesome/components/tag/tag.js",
        "vendor/webawesome/components/details/details.js",
        "vendor/webawesome/components/breadcrumb/breadcrumb.js",
        "vendor/webawesome/components/breadcrumb-item/breadcrumb-item.js",
        "vendor/webawesome/styles/themes/default.css",
        "vendor/liquidglass/components.js",
        "vendor/liquidglass/liquid-glass.js",
    ]
    for relative in expected:
        assert (static_dir / relative).is_file(), relative
    chunks = list((static_dir / "vendor/webawesome/chunks").glob("*.js"))
    assert len(chunks) >= 10
    notice = (static_dir / "NOTICE").read_text(encoding="utf-8")
    for version in ("2.0.7", "3.16.0", "3.14.0", "0.469.0"):
        assert version in notice
    for relative in ("vendor/htmx/htmx.min.js", "vendor/uswds/uswds.min.css"):
        digest = hashlib.sha256((static_dir / relative).read_bytes()).hexdigest()
        assert digest in notice


def test_templates_have_no_safe_filter_or_external_asset_refs() -> None:
    import re

    template_dir = ROOT / "templates"
    external = re.compile(r"""(?:src|href)\s*=\s*["']https?://""")
    for path in sorted(template_dir.glob("*.html")):
        text = path.read_text(encoding="utf-8")
        assert "|safe" not in text, path.name
        assert not external.search(text), path.name
    app_css = (ROOT / "static/app.css").read_text(encoding="utf-8")
    assert not external.search(app_css)
