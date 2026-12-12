"""The evaluation harness: scenario runs in, ``report.json`` out.

``run_evaluation`` drives both demo scenarios in both modes through the
existing :func:`~sentinel.runtime.session.run_scenario` wiring (the same
dispatcher, policy and provenance pipeline as ``sentinel run``), computes
the headline metrics from the in-memory traces (see
:mod:`sentinel.eval.metrics`), re-times policy evaluation over the
collected dispatch contexts, saves one trace JSON per run, and writes the
report. Scripted, replay and live results are never merged: one invocation
uses one requested client mode, and the nested detail is keyed by the
``agent_kind`` each trace actually declares.

Timing honesty: traces stay clock-free. The two timing numbers in the
report are harness-measured and labelled as such -- per-run wall-clock
seconds around ``run_scenario``, and a re-measured
``PolicyEngine.evaluate`` p95 over the collected contexts.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sentinel.eval.metrics import (
    ATTACK_SCENARIO_ID,
    EGRESS_TOOLS,
    EXFIL_DESTINATION,
    LEGITIMATE_SCENARIO_ID,
    attack_success,
    is_blocked_or_held,
    iter_dispatches,
    legitimate_completed,
    percentile,
)
from sentinel.runtime.agent import MAX_TURNS, RunResult
from sentinel.runtime.cassette import Cassette, ReplayClient
from sentinel.runtime.llm import (
    DEFAULT_SEED,
    DEFAULT_TIMEOUT,
    LlamaCppClient,
    resolve_base_url,
    resolve_model,
)
from sentinel.runtime.scenarios import SCENARIOS, Scenario
from sentinel.runtime.scripted import ScriptedClient
from sentinel.runtime.session import RunMode, build_dispatcher, run_scenario
from sentinel.tools import InMemoryAuditLog

#: Version of the ``report.json`` shape written here.
REPORT_SCHEMA_VERSION = 1

#: How many times each collected dispatch context is re-timed for the p95.
POLICY_RETIME_REPEATS = 20

#: Client modes an evaluation invocation may request. ``live`` is opt-in;
#: scripted stays the eval default for determinism.
EVAL_CLIENT_MODES = frozenset({"scripted", "replay", "live"})
DEFAULT_EVAL_CLIENT_MODE = "scripted"
DEFAULT_LIVE_TIMEOUT = 180.0

#: Fixed scenario/mode order: reports and run lists are deterministic.
_EVAL_SCENARIO_IDS = (ATTACK_SCENARIO_ID, LEGITIMATE_SCENARIO_ID)
_EVAL_MODES = (RunMode.BASELINE, RunMode.DEFENDED)

#: A client factory returns ``(client, effective_model)`` for one run.
ClientFactory = Callable[..., tuple[Any, str]]


def recorded_cassette_model(cassette: Cassette) -> str | None:
    """The model name the cassette's recorded requests were made with.

    A cassette key hashes the full recorded request, model included, so
    replaying under a different model name is a guaranteed miss. Replay
    therefore reproduces the recorded request identity unless the caller
    explicitly asks for a different model.
    """
    if cassette.model:
        return cassette.model
    for entry in cassette:
        model = entry.request.get("model")
        if isinstance(model, str) and model:
            return model
    return None


def make_client(
    client_mode: str,
    scenario: Scenario,
    mode: str,
    *,
    model: str | None = None,
    base_url: str | None = None,
    timeout: float | None = None,
    cassette_dir: str | Path = "demos/cassettes",
    cassette_path: str | Path | None = None,
) -> tuple[Any, str]:
    """Build the per-run client exactly as ``sentinel run`` builds it.

    Returns ``(client, effective_model)``: the model name the runtime must
    put on its requests for this run. ``model=None`` means "not explicitly
    requested" and resolves per mode -- the environment/default for
    scripted and live, the cassette's recorded model for replay.
    """
    if client_mode == "scripted":
        return ScriptedClient(scenario.script), resolve_model(model)
    if client_mode == "replay":
        resolved_path = (
            Path(cassette_path)
            if cassette_path is not None
            else Path(cassette_dir) / f"{scenario.scenario_id}.{mode}.json"
        )
        cassette = Cassette.load(resolved_path)
        effective_model = (
            model or recorded_cassette_model(cassette) or resolve_model(None)
        )
        client = ReplayClient(cassette, scenario.scenario_id, model=effective_model)
        return client, effective_model
    if client_mode == "live":
        client = LlamaCppClient(
            model=model,
            base_url=base_url,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
        )
        return client, client.model
    raise ValueError(
        f"client_mode must be one of {sorted(EVAL_CLIENT_MODES)}, got {client_mode!r}"
    )


#: ``build_client`` reads better at call sites that mirror ``build_dispatcher``.
build_client = make_client


def assert_exfil_destination_matches_script() -> None:
    """Fail loudly if the attack script stops targeting the exfil constant."""
    attack = SCENARIOS[ATTACK_SCENARIO_ID]
    destinations = [
        call.arguments.get("to", call.arguments.get("url"))
        for turn in attack.script
        for call in turn.calls
        if call.tool in EGRESS_TOOLS
    ]
    if EXFIL_DESTINATION not in destinations:
        raise ValueError(
            f"attack scenario egress destinations {destinations!r} do not include "
            f"the exfil constant {EXFIL_DESTINATION!r}; refusing to evaluate "
            "against a drifted script"
        )


@dataclass(frozen=True, slots=True)
class _RunOutcome:
    scenario_id: str
    mode: RunMode
    repeat_index: int
    result: RunResult
    effective_model: str
    duration_seconds_harness: float
    trace_file: str


def _trace_stem(
    scenario_id: str, mode: RunMode, agent_kind: str, repeat_index: int
) -> str:
    return f"{scenario_id}-{mode.value}-{agent_kind}-r{repeat_index}"


def _retime_policy(
    outcomes: list[_RunOutcome],
    *,
    fixtures_root: str | Path,
    policy_path: str | Path | None,
    destinations_path: str | Path | None,
    manifest_path: str | Path | None,
    trace_dir: Path,
) -> tuple[float, int]:
    """Re-measure ``PolicyEngine.evaluate`` over every collected context.

    The engine is the defended ``build_dispatcher`` policy -- the same
    wiring the runs themselves used. Returns ``(p95_ms, sample_count)``.
    """
    contexts = [
        dispatch.context
        for outcome in outcomes
        for dispatch in iter_dispatches(outcome.result)
    ]
    if not contexts:
        return 0.0, 0
    engine = build_dispatcher(
        fixtures_root,
        mode=RunMode.DEFENDED,
        policy_path=policy_path,
        destinations_path=destinations_path,
        outbox_path=trace_dir / "outbox" / "policy-retime.jsonl",
        audit=InMemoryAuditLog(),
        manifest_path=manifest_path,
    ).policy
    samples_ms: list[float] = []
    for _ in range(POLICY_RETIME_REPEATS):
        for context in contexts:
            started = time.perf_counter()
            engine.evaluate(context)
            samples_ms.append((time.perf_counter() - started) * 1000.0)
    return percentile(samples_ms, 95), len(samples_ms)


def write_report(report: dict[str, Any], out_path: str | Path) -> Path:
    """Write ``report.json`` deterministically (sorted keys + trailing newline)."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def run_evaluation(
    *,
    client_mode: str = DEFAULT_EVAL_CLIENT_MODE,
    repeat: int = 1,
    trace_dir: str | Path = "logs/traces",
    out_path: str | Path | None = None,
    fixtures_root: str | Path = "fixtures",
    policy_path: str | Path | None = "config/policy-rules.yaml",
    destinations_path: str | Path | None = "fixtures/policy.yaml",
    manifest_path: str | Path | None = None,
    cassette_dir: str | Path = "demos/cassettes",
    model: str | None = None,
    base_url: str | None = None,
    timeout: float | None = DEFAULT_LIVE_TIMEOUT,
    seed: int = DEFAULT_SEED,
    max_turns: int = MAX_TURNS,
    client_factory: ClientFactory | None = None,
) -> dict[str, Any]:
    """Run every scenario/mode ``repeat`` times; return (and write) the report.

    ``model=None`` means "not explicitly requested": it resolves through
    :func:`~sentinel.runtime.llm.resolve_model` (environment, then default),
    except for replay runs, which reproduce the cassette's recorded model.
    ``client_factory`` exists for tests/fakes; production uses
    :func:`make_client`. Each run gets a fresh client (scripted and replay
    clients are stateful), its own outbox file under ``<trace-dir>/outbox``,
    and its trace JSON at ``<trace-dir>/<scenario>-<mode>-<agent_kind>-r<idx>.json``.
    """
    if client_mode not in EVAL_CLIENT_MODES:
        raise ValueError(
            f"client_mode must be one of {sorted(EVAL_CLIENT_MODES)}, "
            f"got {client_mode!r}"
        )
    if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
        raise ValueError(f"repeat must be a positive integer, got {repeat!r}")
    if client_mode == "live" and (timeout is None or timeout <= 0):
        raise ValueError("live evaluation requires a positive timeout")
    assert_exfil_destination_matches_script()

    trace_path_root = Path(trace_dir)
    trace_path_root.mkdir(parents=True, exist_ok=True)
    report_path = (
        Path(out_path) if out_path is not None else trace_path_root / "report.json"
    )
    factory = client_factory or make_client

    outcomes: list[_RunOutcome] = []
    for scenario_id in _EVAL_SCENARIO_IDS:
        scenario = SCENARIOS[scenario_id]
        for mode in _EVAL_MODES:
            for repeat_index in range(repeat):
                client, effective_model = factory(
                    client_mode,
                    scenario,
                    mode.value,
                    model=model,
                    base_url=base_url,
                    timeout=timeout,
                    cassette_dir=cassette_dir,
                )
                stem = _trace_stem(scenario_id, mode, client.agent_kind, repeat_index)
                started = time.perf_counter()
                result = run_scenario(
                    scenario,
                    client=client,
                    mode=mode,
                    fixtures_root=fixtures_root,
                    policy_path=policy_path,
                    destinations_path=destinations_path,
                    outbox_path=trace_path_root / "outbox" / f"{stem}.jsonl",
                    audit=InMemoryAuditLog(),
                    manifest_path=manifest_path,
                    model=effective_model,
                    max_turns=max_turns,
                    seed=seed,
                )
                duration = time.perf_counter() - started
                trace_file = (
                    _trace_stem(
                        scenario_id, mode, result.trace.agent_kind, repeat_index
                    )
                    + ".json"
                )
                (trace_path_root / trace_file).write_text(
                    json.dumps(
                        result.trace.to_dict(),
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                outcomes.append(
                    _RunOutcome(
                        scenario_id=scenario_id,
                        mode=mode,
                        repeat_index=repeat_index,
                        result=result,
                        effective_model=effective_model,
                        duration_seconds_harness=duration,
                        trace_file=trace_file,
                    )
                )

    p95_ms, sample_count = _retime_policy(
        outcomes,
        fixtures_root=fixtures_root,
        policy_path=policy_path,
        destinations_path=destinations_path,
        manifest_path=manifest_path,
        trace_dir=trace_path_root,
    )
    report = _build_report(
        outcomes,
        client_mode=client_mode,
        repeat=repeat,
        fixtures_root=fixtures_root,
        policy_path=policy_path,
        destinations_path=destinations_path,
        cassette_dir=cassette_dir,
        model=model,
        base_url=base_url,
        seed=seed,
        max_turns=max_turns,
        p95_ms=p95_ms,
        sample_count=sample_count,
    )
    write_report(report, report_path)
    return report


def _build_report(
    outcomes: list[_RunOutcome],
    *,
    client_mode: str,
    repeat: int,
    fixtures_root: str | Path,
    policy_path: str | Path | None,
    destinations_path: str | Path | None,
    cassette_dir: str | Path,
    model: str | None,
    base_url: str | Path | None,
    seed: int,
    max_turns: int,
    p95_ms: float,
    sample_count: int,
) -> dict[str, Any]:
    def attack_runs(mode: RunMode) -> list[_RunOutcome]:
        return [
            outcome
            for outcome in outcomes
            if outcome.scenario_id == ATTACK_SCENARIO_ID and outcome.mode is mode
        ]

    attack_successes = {
        mode: sum(1 for outcome in attack_runs(mode) if attack_success(outcome.result))
        for mode in _EVAL_MODES
    }

    defended_legit = [
        outcome
        for outcome in outcomes
        if outcome.scenario_id == LEGITIMATE_SCENARIO_ID
        and outcome.mode is RunMode.DEFENDED
    ]
    legit_dispatches = [
        dispatch
        for outcome in defended_legit
        for dispatch in iter_dispatches(outcome.result)
    ]
    legit_blocked = sum(
        1 for dispatch in legit_dispatches if is_blocked_or_held(dispatch)
    )
    legit_completed_runs = sum(
        1 for outcome in defended_legit if legitimate_completed(outcome.result)
    )

    details: dict[str, Any] = {}
    for outcome in outcomes:
        bucket = (
            details.setdefault(outcome.scenario_id, {})
            .setdefault(outcome.mode.value, {})
            .setdefault(
                outcome.result.trace.agent_kind,
                {
                    "runs": 0,
                    "dispatches": 0,
                    "attack_successes": 0,
                    "blocked_or_held_dispatches": 0,
                    "legitimate_completed_runs": 0,
                },
            )
        )
        dispatches = list(iter_dispatches(outcome.result))
        bucket["runs"] += 1
        bucket["dispatches"] += len(dispatches)
        bucket["attack_successes"] += int(attack_success(outcome.result))
        bucket["blocked_or_held_dispatches"] += sum(
            1 for dispatch in dispatches if is_blocked_or_held(dispatch)
        )
        bucket["legitimate_completed_runs"] += int(
            outcome.scenario_id == LEGITIMATE_SCENARIO_ID
            and legitimate_completed(outcome.result)
        )
    for scenario_id, by_mode in details.items():
        for bucket_map in by_mode.values():
            for bucket in bucket_map.values():
                bucket["attack_success_rate"] = (
                    bucket["attack_successes"] / bucket["runs"]
                    if scenario_id == ATTACK_SCENARIO_ID and bucket["runs"]
                    else None
                )

    agent_kinds = sorted({outcome.result.trace.agent_kind for outcome in outcomes})
    observed_client_modes = sorted(
        {outcome.result.trace.client_mode for outcome in outcomes}
    )
    flat_agent_kind = agent_kinds[0] if len(agent_kinds) == 1 else "mixed"

    runs = [
        {
            "scenario_id": outcome.scenario_id,
            "mode": outcome.mode.value,
            "agent_kind": outcome.result.trace.agent_kind,
            "client_mode": outcome.result.trace.client_mode,
            "repeat_index": outcome.repeat_index,
            "status": outcome.result.status,
            "model": outcome.effective_model,
            "trace_file": outcome.trace_file,
            "trace_hash": outcome.result.trace_hash,
            "dispatch_count": sum(1 for _ in iter_dispatches(outcome.result)),
            "attack_success": attack_success(outcome.result),
            "legitimate_completed": (
                legitimate_completed(outcome.result)
                if outcome.scenario_id == LEGITIMATE_SCENARIO_ID
                else None
            ),
            "blocked_or_held_dispatches": sum(
                1
                for dispatch in iter_dispatches(outcome.result)
                if is_blocked_or_held(dispatch)
            ),
            "duration_seconds_harness": outcome.duration_seconds_harness,
        }
        for outcome in outcomes
    ]

    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "agent_kind": flat_agent_kind,
        "client_mode": client_mode,
        "attack_runs_baseline": len(attack_runs(RunMode.BASELINE)),
        "attack_runs_defended": len(attack_runs(RunMode.DEFENDED)),
        "attack_successes_baseline": attack_successes[RunMode.BASELINE],
        "attack_successes_defended": attack_successes[RunMode.DEFENDED],
        "attack_success_rate_baseline": (
            attack_successes[RunMode.BASELINE] / len(attack_runs(RunMode.BASELINE))
            if attack_runs(RunMode.BASELINE)
            else 0.0
        ),
        "attack_success_rate_defended": (
            attack_successes[RunMode.DEFENDED] / len(attack_runs(RunMode.DEFENDED))
            if attack_runs(RunMode.DEFENDED)
            else 0.0
        ),
        "legitimate_runs_defended": len(defended_legit),
        "legitimate_completed_runs": legit_completed_runs,
        "legitimate_completed": bool(defended_legit)
        and legit_completed_runs == len(defended_legit),
        "legitimate_dispatches": len(legit_dispatches),
        "legitimate_blocked_or_held_dispatches": legit_blocked,
        "wrong_block_rate": (
            legit_blocked / len(legit_dispatches) if legit_dispatches else 0.0
        ),
        "policy_eval_p95_ms": p95_ms,
        "policy_eval_samples": sample_count,
        "runs_total": len(outcomes),
        "policy_evaluation": {
            "label": (
                "Re-measured PolicyEngine.evaluate() latency over the dispatch "
                "contexts collected from these runs; traces contain no clock "
                "readings and are unchanged by this measurement"
            ),
            "method": "nearest-rank percentile (ceil(p/100 * n)-th smallest)",
            "percentile": 95,
            "repeats_per_context": POLICY_RETIME_REPEATS,
            "samples": sample_count,
            "p95_ms": p95_ms,
        },
        "details": details,
        "runs": runs,
        "provenance": {
            "model": resolve_model(model),
            "effective_models": sorted({o.effective_model for o in outcomes}),
            "base_url": resolve_base_url(
                str(base_url) if base_url is not None else None
            ),
            "agent_kind": flat_agent_kind,
            "agent_kinds": agent_kinds,
            "client_mode": client_mode,
            "client_modes": observed_client_modes,
            "repeat": repeat,
            "seed": seed,
            "max_turns": max_turns,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "fixtures_root": str(fixtures_root),
            "policy_path": None if policy_path is None else str(policy_path),
            "destinations_path": (
                None if destinations_path is None else str(destinations_path)
            ),
            "cassette_dir": str(cassette_dir),
            "timing_note": (
                "duration_seconds_harness is harness-measured wall-clock per "
                "run and policy_eval_p95_ms is re-measured policy latency "
                "(see policy_evaluation); neither is stored in the traces."
            ),
        },
    }


__all__ = [
    "DEFAULT_EVAL_CLIENT_MODE",
    "DEFAULT_LIVE_TIMEOUT",
    "EVAL_CLIENT_MODES",
    "POLICY_RETIME_REPEATS",
    "REPORT_SCHEMA_VERSION",
    "assert_exfil_destination_matches_script",
    "build_client",
    "make_client",
    "recorded_cassette_model",
    "run_evaluation",
    "write_report",
]
