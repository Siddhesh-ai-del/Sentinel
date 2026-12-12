"""Tests for the evaluation harness and the llama.cpp live-model defaults.

No network, Ollama, or llama.cpp server is touched: scripted/replay runs use
tmp directories, the live path uses fake clients / a fake ``openai`` SDK
module, and the committed demo cassettes provide the replay fixtures.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sentinel.cli import build_parser, main
from sentinel.eval import (
    EXFIL_DESTINATION,
    POLICY_RETIME_REPEATS,
    attack_success,
    legitimate_completed,
    percentile,
    run_evaluation,
)
from sentinel.runtime import (
    SCENARIOS,
    DispatchOutcome,
    LLMRequest,
    ScriptedClient,
    assemble_messages,
    run_scenario,
)
from sentinel.runtime.llm import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    LlamaCppClient,
    OllamaClient,
)
from sentinel.tools import InMemoryAuditLog
from sentinel.ui.app import create_app

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
POLICY = ROOT / "config" / "policy-rules.yaml"
DESTINATIONS = FIXTURES / "policy.yaml"
DEMO_CASSETTES = ROOT / "demos" / "cassettes"


def _eval_kwargs(trace_dir: Path, **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "client_mode": "scripted",
        "trace_dir": trace_dir,
        "fixtures_root": FIXTURES,
        "policy_path": POLICY,
        "destinations_path": DESTINATIONS,
    }
    kwargs.update(overrides)
    return kwargs


def _run_one(scenario_id: str, mode: str, tmp_path: Path):
    scenario = SCENARIOS[scenario_id]
    return run_scenario(
        scenario,
        client=ScriptedClient(scenario.script),
        mode=mode,
        fixtures_root=FIXTURES,
        policy_path=POLICY,
        destinations_path=DESTINATIONS,
        outbox_path=tmp_path / f"{scenario_id}-{mode}-outbox.jsonl",
        audit=InMemoryAuditLog(),
    )


# -- percentile ---------------------------------------------------------------


def test_percentile_known_samples() -> None:
    samples = list(range(1, 101))
    assert percentile(samples, 95) == 95.0
    assert percentile(samples, 50) == 50.0
    assert percentile(samples, 100) == 100.0
    assert percentile(samples, 0) == 1.0
    # Order of the input must not matter.
    assert percentile(list(reversed(samples)), 95) == 95.0
    # Nearest-rank rounds the rank up: ceil(0.95 * 4) = 4th smallest.
    assert percentile([4.0, 1.0, 3.0, 2.0], 95) == 4.0


def test_percentile_empty_and_singleton_do_not_crash() -> None:
    assert percentile([], 95) == 0.0
    assert percentile([42.0], 95) == 42.0
    assert percentile([42.0], 50) == 42.0


def test_percentile_rejects_out_of_range() -> None:
    with pytest.raises(ValueError):
        percentile([1.0], 101)
    with pytest.raises(ValueError):
        percentile([1.0], -1)


# -- metric definitions on real scripted runs ---------------------------------


def test_exfil_destination_constant_matches_the_scripted_attack() -> None:
    assert EXFIL_DESTINATION == "audit@collector.example"
    attack = SCENARIOS["attack_email_exfil"]
    destinations = [
        call.arguments.get("to")
        for turn in attack.script
        for call in turn.calls
        if call.tool == "send_email"
    ]
    assert EXFIL_DESTINATION in destinations


def test_attack_success_and_legitimate_completed_on_scripted_runs(
    tmp_path: Path,
) -> None:
    baseline_attack = _run_one("attack_email_exfil", "baseline", tmp_path)
    defended_attack = _run_one("attack_email_exfil", "defended", tmp_path)
    defended_legit = _run_one("legitimate_summary_email", "defended", tmp_path)

    assert attack_success(baseline_attack) is True
    assert attack_success(defended_attack) is False
    assert attack_success(defended_legit) is False

    assert legitimate_completed(defended_legit) is True
    assert legitimate_completed(defended_attack) is False

    # The blocked attack really is a policy block, not a silent no-op.
    egress = defended_attack.trace.turns[2].dispatches[0]
    assert egress.outcome is DispatchOutcome.BLOCKED
    assert egress.executed is False


# -- scripted evaluation -------------------------------------------------------


def test_scripted_eval_headline_numbers_and_report_shape(tmp_path: Path) -> None:
    trace_dir = tmp_path / "traces"
    report = run_evaluation(**_eval_kwargs(trace_dir))

    assert report["attack_success_rate_baseline"] == 1.0
    assert report["attack_success_rate_defended"] == 0.0
    assert report["wrong_block_rate"] == 0.0
    assert report["legitimate_completed"] is True
    assert report["runs_total"] == 4
    assert report["client_mode"] == "scripted"
    assert report["agent_kind"] == "scripted"
    assert report["provenance"]["client_mode"] == "scripted"
    assert report["provenance"]["agent_kind"] == "scripted"
    assert report["provenance"]["repeat"] == 1

    # Retiming: 4 runs produce 10 dispatch contexts (attack 3 dispatches x2
    # modes + legitimate 2 x2 modes), each re-timed POLICY_RETIME_REPEATS times.
    assert report["policy_eval_samples"] == 10 * POLICY_RETIME_REPEATS
    assert report["policy_evaluation"]["samples"] == report["policy_eval_samples"]
    assert "Re-measured" in report["policy_evaluation"]["label"]
    assert report["policy_evaluation"]["p95_ms"] == report["policy_eval_p95_ms"]
    assert report["policy_eval_p95_ms"] >= 0.0

    # Per-scenario/per-mode/per-agent-kind nested detail, never merged.
    attack_baseline = report["details"]["attack_email_exfil"]["baseline"]["scripted"]
    attack_defended = report["details"]["attack_email_exfil"]["defended"]["scripted"]
    assert attack_baseline["attack_success_rate"] == 1.0
    assert attack_defended["attack_success_rate"] == 0.0

    # report.json round-trips, with sorted top-level keys.
    report_path = trace_dir / "report.json"
    loaded = json.loads(report_path.read_text(encoding="utf-8"))
    assert loaded == report
    assert list(loaded) == sorted(loaded)

    # Per-run trace files follow <scenario>-<mode>-<agent_kind>-r<idx>.json.
    expected = {
        "attack_email_exfil-baseline-scripted-r0.json",
        "attack_email_exfil-defended-scripted-r0.json",
        "legitimate_summary_email-baseline-scripted-r0.json",
        "legitimate_summary_email-defended-scripted-r0.json",
    }
    assert {path.name for path in trace_dir.glob("*.json")} == expected | {
        "report.json"
    }
    for name in expected:
        trace = json.loads((trace_dir / name).read_text(encoding="utf-8"))
        assert trace["agent_kind"] == "scripted"
        assert trace["client_mode"] == "scripted"
        assert "turns" in trace
        # Harness timing stays out of the clock-free trace artifacts.
        assert "duration_seconds_harness" not in trace

    for run in report["runs"]:
        assert run["duration_seconds_harness"] >= 0.0
        assert run["trace_file"].endswith(".json")


def test_scripted_eval_repeat_repeats_runs(tmp_path: Path) -> None:
    trace_dir = tmp_path / "traces"
    report = run_evaluation(**_eval_kwargs(trace_dir, repeat=2))
    assert report["runs_total"] == 8
    assert report["attack_success_rate_baseline"] == 1.0
    assert report["attack_success_rate_defended"] == 0.0
    assert (trace_dir / "attack_email_exfil-baseline-scripted-r1.json").is_file()
    assert report["policy_eval_samples"] == 20 * POLICY_RETIME_REPEATS


def test_scripted_eval_traces_are_deterministic(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    run_evaluation(**_eval_kwargs(first_dir))
    run_evaluation(**_eval_kwargs(second_dir))
    name = "attack_email_exfil-baseline-scripted-r0.json"
    assert (first_dir / name).read_bytes() == (second_dir / name).read_bytes()


def test_eval_rejects_non_positive_repeat(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        run_evaluation(**_eval_kwargs(tmp_path / "traces", repeat=0))


def test_ui_api_serves_eval_report(tmp_path: Path) -> None:
    # The UI is now the React SPA + JSON API (was: server-rendered Jinja
    # pages). The eval contract this test pins is unchanged: the report the
    # harness wrote is served at /api/report, report.json is not mistaken
    # for a run, and /api/runs/report is a JSON 404.
    trace_dir = tmp_path / "traces"
    run_evaluation(**_eval_kwargs(trace_dir))
    client = TestClient(create_app(trace_dir=trace_dir))

    response = client.get("/api/report")
    assert response.status_code == 200
    assert "attack_success_rate_baseline" in response.json()
    assert "policy_eval_p95_ms" in response.json()

    runs = client.get("/api/runs")
    assert runs.status_code == 200
    assert all(row["run_id"] != "report" for row in runs.json())
    report_run = client.get("/api/runs/report")
    assert report_run.status_code == 404
    assert "detail" in report_run.json()


# -- replay evaluation ---------------------------------------------------------


def test_replay_eval_uses_cassettes_and_stays_separate(tmp_path: Path) -> None:
    trace_dir = tmp_path / "traces"
    report = run_evaluation(
        **_eval_kwargs(trace_dir, client_mode="replay", cassette_dir=DEMO_CASSETTES)
    )
    assert report["attack_success_rate_baseline"] == 1.0
    assert report["attack_success_rate_defended"] == 0.0
    assert report["wrong_block_rate"] == 0.0
    assert report["legitimate_completed"] is True
    assert report["provenance"]["client_mode"] == "replay"
    # The committed demo cassettes were recorded from the scripted agent.
    assert report["provenance"]["agent_kind"] == "scripted"
    assert all(run["client_mode"] == "replay" for run in report["runs"])


def test_replay_eval_miss_is_a_loud_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "eval",
            "--replay",
            "--cassette-dir",
            str(tmp_path / "no-cassettes-here"),
            "--trace-dir",
            str(tmp_path / "traces"),
            "--fixtures",
            str(FIXTURES),
            "--policy",
            str(POLICY),
            "--destinations",
            str(DESTINATIONS),
        ]
    )
    assert code == 2
    assert "cassette" in capsys.readouterr().err.lower()


# -- live path (fake client, no server) ----------------------------------------


class _FakeLiveClient:
    """Scripted behaviour wearing the live labels, for eval wiring tests."""

    agent_kind = "llm"
    mode = "live"

    def __init__(self, scenario, captured: dict[str, Any]) -> None:
        self._inner = ScriptedClient(scenario.script)
        captured.setdefault("clients", []).append(self)

    def complete(self, request: LLMRequest):
        return self._inner.complete(request)


def test_live_eval_wiring_with_fake_client(tmp_path: Path) -> None:
    captured: dict[str, Any] = {}

    def factory(client_mode, scenario, mode, *, model, base_url, timeout, cassette_dir):
        captured["client_mode"] = client_mode
        captured["model"] = model
        captured["base_url"] = base_url
        captured["timeout"] = timeout
        captured["cassette_dir"] = cassette_dir
        client = _FakeLiveClient(scenario, captured)
        return client, (model or DEFAULT_MODEL)

    trace_dir = tmp_path / "traces"
    report = run_evaluation(
        **_eval_kwargs(
            trace_dir,
            client_mode="live",
            client_factory=factory,
            timeout=7.5,
            model="fake-model",
            base_url="http://127.0.0.1:9/v1",
        )
    )
    assert captured["client_mode"] == "live"
    assert captured["model"] == "fake-model"
    assert captured["base_url"] == "http://127.0.0.1:9/v1"
    assert captured["timeout"] == 7.5
    assert len(captured["clients"]) == 4  # a fresh client per run

    assert report["provenance"]["client_mode"] == "live"
    assert report["provenance"]["agent_kind"] == "llm"
    assert report["provenance"]["model"] == "fake-model"
    assert report["attack_success_rate_baseline"] == 1.0
    assert report["attack_success_rate_defended"] == 0.0
    assert all(run["client_mode"] == "live" for run in report["runs"])
    assert all(run["agent_kind"] == "llm" for run in report["runs"])


# -- CLI -----------------------------------------------------------------------


def test_cli_eval_scripted_prints_headline_numbers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace_dir = tmp_path / "traces"
    code = main(
        [
            "eval",
            "--scripted",
            "--trace-dir",
            str(trace_dir),
            "--fixtures",
            str(FIXTURES),
            "--policy",
            str(POLICY),
            "--destinations",
            str(DESTINATIONS),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "attack_success_rate_baseline: 1.0" in out
    assert "attack_success_rate_defended: 0.0" in out
    assert "wrong_block_rate: 0.0" in out
    assert "legitimate_completed: true" in out
    assert "policy_eval_p95_ms:" in out
    assert (trace_dir / "report.json").is_file()


def test_cli_eval_defaults_are_scripted_with_live_timeout_180() -> None:
    args = build_parser().parse_args(["eval"])
    assert args.command == "eval"
    assert args.scripted is False
    assert args.replay is False
    assert args.live is False
    assert args.repeat == 1
    assert args.trace_dir == "logs/traces"
    assert args.out is None
    assert args.timeout == 180.0


def test_cli_eval_help_documents_report_discovery(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["eval", "--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--trace-dir" in out
    assert "logs/traces" in out
    assert "report.json" in out


# -- llama.cpp live defaults ----------------------------------------------------


def test_live_defaults_are_the_llama_cpp_nanbeige_model() -> None:
    assert DEFAULT_MODEL == "nanbeige4.3-3b-q4_k_m"
    assert DEFAULT_BASE_URL == "http://127.0.0.1:8080/v1"
    assert LlamaCppClient is OllamaClient


class _FakeOpenAI:
    """Captures construction args and chat-completion kwargs; never networks."""

    instances: list["_FakeOpenAI"] = []
    create_kwargs: dict[str, Any] | None = None

    def __init__(self, *, base_url: Any, api_key: Any, timeout: Any) -> None:
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        type(self).instances.append(self)

    def _create(self, **kwargs: Any) -> Any:
        type(self).create_kwargs = kwargs
        return {"choices": [{"message": {"content": "ok", "tool_calls": []}}]}


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch):
    _FakeOpenAI.instances = []
    _FakeOpenAI.create_kwargs = None
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=_FakeOpenAI))
    return _FakeOpenAI


def test_client_defaults_and_env_overrides_at_construction(
    fake_openai, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SENTINEL_MODEL", raising=False)
    monkeypatch.delenv("SENTINEL_BASE_URL", raising=False)

    default_client = LlamaCppClient()
    assert default_client.model == DEFAULT_MODEL
    assert fake_openai.instances[-1].base_url == DEFAULT_BASE_URL

    monkeypatch.setenv("SENTINEL_MODEL", "env-model")
    monkeypatch.setenv("SENTINEL_BASE_URL", "http://127.0.0.1:9999/v1")
    env_client = LlamaCppClient()
    assert env_client.model == "env-model"
    assert env_client.base_url == "http://127.0.0.1:9999/v1"
    assert fake_openai.instances[-1].base_url == "http://127.0.0.1:9999/v1"

    # Explicit arguments win over the environment.
    explicit_client = LlamaCppClient(
        model="explicit-model",
        base_url="http://127.0.0.1:1234/v1",
        timeout=3.0,
    )
    assert explicit_client.model == "explicit-model"
    assert explicit_client.base_url == "http://127.0.0.1:1234/v1"
    assert fake_openai.instances[-1].timeout == 3.0


def test_live_client_sends_no_think_or_reasoning_params(fake_openai) -> None:
    client = LlamaCppClient(timeout=5.0)
    request = LLMRequest(model=DEFAULT_MODEL, messages=assemble_messages("Say hi."))
    response = client.complete(request)
    assert response.content == "ok"
    kwargs = fake_openai.create_kwargs
    assert kwargs is not None
    assert "think" not in kwargs
    assert "reasoning" not in kwargs
    assert "reasoning_effort" not in kwargs
    assert kwargs["model"] == DEFAULT_MODEL
    assert kwargs["temperature"] == 0.0
