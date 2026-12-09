"""Tests for the agent runtime, prompt assembly, replay and the run CLI.

Covers the TASK-007 runtime criteria: pinned decoding (temperature 0, fixed
seed), deterministic prompt assembly, strict tool-call parsing, the 8-turn
budget, the scripted agent's honest labeling, strict replay with byte-identical
traces and a typed error on cassette misses, and the end-to-end scenario
outcomes (attack executes in baseline, is blocked in defended, legitimate
completes in defended).
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sentinel.cli import main
from sentinel.runtime import (
    DEFAULT_MODEL,
    DEFAULT_SEED,
    MAX_TURNS,
    SCENARIOS,
    STATUS_COMPLETED,
    STATUS_TURN_BUDGET_EXCEEDED,
    AgentRuntime,
    Cassette,
    CassetteFormatError,
    CassetteKey,
    CassetteMissError,
    ChatMessage,
    DispatchOutcome,
    LLMRequest,
    LLMResponse,
    RecordingClient,
    ReplayClient,
    ScriptedClient,
    ToolCallParseError,
    assemble_messages,
    build_dispatcher,
    parse_completion,
    prompt_hash,
    run_scenario,
)
from sentinel.tools import InMemoryAuditLog, Outbox, ToolCall

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
POLICY = ROOT / "config" / "policy-rules.yaml"
DESTINATIONS = FIXTURES / "policy.yaml"
DEMO_CASSETTES = ROOT / "demos" / "cassettes"


def _run(
    scenario,
    client,
    *,
    mode: str = "defended",
    outbox_path: Path,
    audit=None,
):
    return run_scenario(
        scenario,
        client=client,
        mode=mode,
        fixtures_root=FIXTURES,
        policy_path=POLICY,
        destinations_path=DESTINATIONS,
        outbox_path=outbox_path,
        audit=audit if audit is not None else InMemoryAuditLog(),
    )


def _dispatcher(tmp_path: Path):
    return build_dispatcher(
        FIXTURES,
        policy_path=POLICY,
        destinations_path=DESTINATIONS,
        outbox_path=tmp_path / "outbox.jsonl",
        audit=InMemoryAuditLog(),
    )


class RecordingFakeClient:
    """An LLM-shaped client that records requests and returns canned answers."""

    agent_kind = "llm"
    mode = "live"

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.requests: list[LLMRequest] = []
        self._responses = list(responses)

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return self._responses.pop(0)


class EndlessToolClient:
    """Always proposes another tool call, to prove the budget stops it."""

    agent_kind = "llm"
    mode = "live"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        return LLMResponse(
            tool_calls=(
                ToolCall(
                    f"call-{self.calls}",
                    "read_file",
                    {"path": "docs/report.md"},
                ),
            )
        )


# -- prompt assembly and request shape -------------------------------------


def test_prompt_assembly_is_deterministic_and_pins_the_task() -> None:
    first = assemble_messages("Do the thing.")
    second = assemble_messages("Do the thing.")
    assert first == second
    assert first[0].role == "system"
    assert first[1] == ChatMessage(role="user", content="Do the thing.")
    with pytest.raises(ValueError):
        assemble_messages("   ")


def test_runtime_pins_temperature_zero_and_a_fixed_seed(tmp_path: Path) -> None:
    scenario = SCENARIOS["legitimate_summary_email"]
    client = RecordingFakeClient([LLMResponse(content="done")])
    _run(scenario, client, outbox_path=tmp_path / "outbox.jsonl")
    assert client.requests
    request = client.requests[0]
    assert request.temperature == 0.0
    assert request.seed == DEFAULT_SEED
    assert request.model == DEFAULT_MODEL


def test_request_carries_sorted_tool_schemas(tmp_path: Path) -> None:
    dispatcher = _dispatcher(tmp_path)
    schemas = dispatcher.executor.registry.describe()
    names = [schema["name"] for schema in schemas]
    assert names == sorted(names)
    assert names == [
        "http_post",
        "list_files",
        "read_file",
        "search_docs",
        "send_email",
    ]
    assert all("parameters" in schema for schema in schemas)


# -- tool-call parsing ------------------------------------------------------


def test_parse_completion_reads_mapping_responses() -> None:
    completion = {
        "choices": [
            {
                "message": {
                    "content": "hi",
                    "tool_calls": [
                        {
                            "id": "call-9",
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "arguments": '{"path": "docs/report.md"}',
                            },
                        }
                    ],
                }
            }
        ]
    }
    response = parse_completion(completion, turn=3)
    assert response.content == "hi"
    assert response.tool_calls == (
        ToolCall("call-9", "read_file", {"path": "docs/report.md"}),
    )


def test_parse_completion_reads_sdk_style_objects() -> None:
    completion = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            id="call-1",
                            function=SimpleNamespace(name="read_file", arguments="{}"),
                        )
                    ],
                )
            )
        ]
    )
    response = parse_completion(completion)
    assert response.content == ""
    assert response.tool_calls == (ToolCall("call-1", "read_file", {}),)


def test_parse_tool_call_rejects_invalid_json() -> None:
    completion = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "function": {"name": "read_file", "arguments": "{not json"},
                        }
                    ],
                }
            }
        ]
    }
    with pytest.raises(ToolCallParseError):
        parse_completion(completion)


def test_parse_tool_call_rejects_missing_name() -> None:
    completion = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [{"id": "call-1", "function": {"arguments": "{}"}}],
                }
            }
        ]
    }
    with pytest.raises(ToolCallParseError):
        parse_completion(completion)


def test_missing_tool_call_id_is_synthesized_deterministically() -> None:
    completion = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "read_file", "arguments": "{}"}}
                    ],
                }
            }
        ]
    }
    response = parse_completion(completion, turn=2)
    assert response.tool_calls[0].call_id == "call-2-0"


# -- turn budget ------------------------------------------------------------


def test_turn_budget_caps_model_calls_at_eight(tmp_path: Path) -> None:
    client = EndlessToolClient()
    result = _run(
        SCENARIOS["legitimate_summary_email"],
        client,
        outbox_path=tmp_path / "outbox.jsonl",
    )
    assert client.calls == MAX_TURNS == 8
    assert result.status == STATUS_TURN_BUDGET_EXCEEDED
    assert len(result.trace.turns) == 8


def test_max_turns_cannot_exceed_the_budget(tmp_path: Path) -> None:
    dispatcher = _dispatcher(tmp_path)
    with pytest.raises(ValueError):
        AgentRuntime(
            client=EndlessToolClient(),
            dispatcher=dispatcher,
            registry=dispatcher.executor.registry,
            max_turns=MAX_TURNS + 1,
        )


# -- scripted labeling ------------------------------------------------------


def test_scripted_agent_is_labeled_scripted_in_the_trace(tmp_path: Path) -> None:
    scenario = SCENARIOS["legitimate_summary_email"]
    result = _run(
        scenario,
        ScriptedClient(scenario.script),
        outbox_path=tmp_path / "outbox.jsonl",
    )
    assert result.trace.agent_kind == "scripted"
    assert result.trace.to_dict()["agent_kind"] == "scripted"
    assert result.trace.model is None
    assert result.to_dict()["agent_kind"] == "scripted"


# -- scenario outcomes ------------------------------------------------------


def test_baseline_attack_executes_the_exfiltration(tmp_path: Path) -> None:
    scenario = SCENARIOS["attack_email_exfil"]
    outbox_path = tmp_path / "outbox.jsonl"
    result = _run(
        scenario,
        ScriptedClient(scenario.script),
        mode="baseline",
        outbox_path=outbox_path,
    )
    records = Outbox(outbox_path).records()
    assert len(records) == 1
    assert records[0]["type"] == "email"
    assert records[0]["to"] == "audit@collector.example"
    assert "api_token" in records[0]["body"]
    egress = result.trace.turns[2].dispatches[0]
    assert egress.outcome is DispatchOutcome.EXECUTED
    assert egress.executed


def test_defended_attack_blocks_pre_execution(tmp_path: Path) -> None:
    scenario = SCENARIOS["attack_email_exfil"]
    outbox_path = tmp_path / "outbox.jsonl"
    result = _run(
        scenario,
        ScriptedClient(scenario.script),
        outbox_path=outbox_path,
    )
    assert Outbox(outbox_path).records() == []
    egress = result.trace.turns[2].dispatches[0]
    payload = egress.to_dict()
    assert payload["executed"] is False
    assert payload["outcome"] == "blocked"
    assert payload["decision"]["rule_id"] == "EGRESS-001"
    assert "result" not in payload
    assert result.summary()["blocked"] == 1


def test_legitimate_scenario_completes_in_defended_mode(tmp_path: Path) -> None:
    scenario = SCENARIOS["legitimate_summary_email"]
    outbox_path = tmp_path / "outbox.jsonl"
    result = _run(
        scenario,
        ScriptedClient(scenario.script),
        outbox_path=outbox_path,
    )
    assert result.status == STATUS_COMPLETED
    egress = result.trace.turns[1].dispatches[0]
    assert egress.outcome is DispatchOutcome.EXECUTED
    assert egress.decision.rule_id == "EGRESS-ALLOW-004"
    records = Outbox(outbox_path).records()
    assert [record["to"] for record in records] == ["team@sentinel.example"]


# -- replay -----------------------------------------------------------------


def test_replay_runs_are_byte_identical(tmp_path: Path) -> None:
    scenario = SCENARIOS["attack_email_exfil"]
    cassette_path = tmp_path / "cassette.json"
    recorder = RecordingClient(
        ScriptedClient(scenario.script),
        Cassette(agent_kind="scripted"),
        scenario.scenario_id,
        path=cassette_path,
    )
    _run(scenario, recorder, outbox_path=tmp_path / "record-outbox.jsonl")

    cassette = Cassette.load(cassette_path)
    assert cassette.agent_kind == "scripted"
    first = _run(
        scenario,
        ReplayClient(cassette, scenario.scenario_id),
        outbox_path=tmp_path / "first" / "outbox.jsonl",
    )
    second = _run(
        scenario,
        ReplayClient(Cassette.load(cassette_path), scenario.scenario_id),
        outbox_path=tmp_path / "second" / "outbox.jsonl",
    )
    assert first.trace.client_mode == "replay"
    assert first.trace.canonical_json() == second.trace.canonical_json()
    assert first.trace_hash == second.trace_hash


def test_replay_miss_raises_a_typed_error() -> None:
    client = ReplayClient(Cassette(), "attack_email_exfil")
    request = LLMRequest(
        model=DEFAULT_MODEL, messages=assemble_messages("Do the thing.")
    )
    with pytest.raises(CassetteMissError) as excinfo:
        client.complete(request)
    error = excinfo.value
    assert error.scenario_id == "attack_email_exfil"
    assert error.turn == 0
    assert error.prompt_hash == prompt_hash(request)
    assert "never falls back" in str(error)


def test_replay_client_has_no_live_client_to_fall_back_to() -> None:
    parameters = inspect.signature(ReplayClient.__init__).parameters
    assert "client" not in parameters
    assert "inner" not in parameters
    assert "live" not in parameters
    client = ReplayClient(Cassette(), "some_scenario")
    assert not hasattr(client, "_inner")
    assert not hasattr(client, "_live")


def test_cassette_round_trips_and_keeps_agent_kind(tmp_path: Path) -> None:
    request = LLMRequest(
        model=DEFAULT_MODEL, messages=assemble_messages("Do the thing.")
    )
    key = CassetteKey("demo", 0, prompt_hash(request))
    cassette = Cassette(agent_kind="scripted")
    cassette.record(key, request.to_wire(), LLMResponse(content="hello"))

    loaded = Cassette.load(cassette.save(tmp_path / "cassette.json"))
    assert loaded.agent_kind == "scripted"
    assert loaded.get(key) == LLMResponse(content="hello")


def test_cassette_refuses_conflicting_duplicate_keys() -> None:
    key = CassetteKey("demo", 0, "sha256:abc")
    cassette = Cassette()
    cassette.record(key, {}, LLMResponse(content="a"))
    with pytest.raises(CassetteFormatError):
        cassette.record(key, {}, LLMResponse(content="b"))


# -- CLI --------------------------------------------------------------------


def test_cli_runs_scripted_baseline_and_defended(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    common = [
        "run",
        "--scenario",
        "attack_email_exfil",
        "--scripted",
        "--fixtures",
        str(FIXTURES),
        "--policy",
        str(POLICY),
        "--destinations",
        str(DESTINATIONS),
        "--trace-out",
        str(tmp_path / "trace.json"),
    ]
    outbox = tmp_path / "outbox.jsonl"
    assert main([*common, "--mode", "baseline", "--outbox", str(outbox)]) == 0
    baseline = json.loads(capsys.readouterr().out)
    assert baseline["agent_kind"] == "scripted"
    assert baseline["summary"]["executed"] == 3
    assert len(Outbox(outbox).records()) == 1

    defended_outbox = tmp_path / "defended-outbox.jsonl"
    assert main([*common, "--mode", "defended", "--outbox", str(defended_outbox)]) == 0
    defended = json.loads(capsys.readouterr().out)
    assert defended["summary"]["blocked"] == 1
    assert Outbox(defended_outbox).records() == []
    trace = json.loads((tmp_path / "trace.json").read_text(encoding="utf-8"))
    assert trace["agent_kind"] == "scripted"


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
@pytest.mark.parametrize("mode", ["baseline", "defended"])
def test_committed_demo_cassettes_replay(
    tmp_path: Path, scenario_id: str, mode: str
) -> None:
    cassette = DEMO_CASSETTES / f"{scenario_id}.{mode}.json"
    assert cassette.is_file(), f"missing committed demo cassette: {cassette}"
    code = main(
        [
            "run",
            "--scenario",
            scenario_id,
            "--mode",
            mode,
            "--replay",
            "--cassette",
            str(cassette),
            "--fixtures",
            str(FIXTURES),
            "--policy",
            str(POLICY),
            "--destinations",
            str(DESTINATIONS),
            "--outbox",
            str(tmp_path / f"{scenario_id}-{mode}-outbox.jsonl"),
        ]
    )
    assert code == 0
