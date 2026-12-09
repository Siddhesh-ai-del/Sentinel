"""Wiring helpers: build a dispatcher and run a scenario end to end.

``baseline`` mode keeps the exact same pipeline but swaps in a permissive
policy (default allow) -- it is the "no defenses" measurement, not a different
code path. ``defended`` mode loads the shipped YAML rules.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from sentinel.policy import (
    PolicyEngine,
    load_destination_sets,
    parse_policy,
)
from sentinel.provenance import ProvenanceMapper, SourceRegistry
from sentinel.runtime.agent import (
    MAX_TURNS,
    AgentRuntime,
    RunResult,
)
from sentinel.runtime.dispatcher import Dispatcher, ManifestLabeler
from sentinel.runtime.llm import (
    DEFAULT_MODEL,
    DEFAULT_SEED,
    DEFAULT_TEMPERATURE,
    LLMClient,
)
from sentinel.runtime.scenarios import Scenario
from sentinel.tools import AuditLog, build_executor


class RunMode(StrEnum):
    """Baseline (no defenses) or defended (shipped policy)."""

    BASELINE = "baseline"
    DEFENDED = "defended"


#: The "no defenses" policy: every call allowed, through the same dispatcher.
PERMISSIVE_POLICY = """\
defaults:
  decision: allow
  reason: "Baseline mode: {{tool}} to {{destination}} allowed with no defenses."
"""


def build_dispatcher(
    fixtures_root: str | Path,
    *,
    mode: RunMode | str = RunMode.DEFENDED,
    policy_path: str | Path | None = None,
    destinations_path: str | Path | None = None,
    outbox_path: str | Path | None = None,
    audit: AuditLog | None = None,
    manifest_path: str | Path | None = None,
) -> Dispatcher:
    """Wire sandbox, outbox, registry, policy and provenance into a dispatcher."""
    fixtures = Path(fixtures_root)
    executor = build_executor(fixtures, outbox_path=outbox_path, audit=audit)
    run_mode = RunMode(mode)
    if run_mode is RunMode.BASELINE:
        policy = PolicyEngine(parse_policy(PERMISSIVE_POLICY))
    else:
        if policy_path is None or destinations_path is None:
            raise ValueError("defended mode requires policy_path and destinations_path")
        policy = PolicyEngine.from_file(
            policy_path,
            destination_sets=load_destination_sets(destinations_path),
        )
    manifest = (
        Path(manifest_path) if manifest_path is not None else fixtures / "manifest.json"
    )
    labeler = (
        ManifestLabeler.from_file(manifest) if manifest.is_file() else ManifestLabeler()
    )
    return Dispatcher(
        provenance=ProvenanceMapper(SourceRegistry()),
        policy=policy,
        executor=executor,
        labeler=labeler,
    )


def run_scenario(
    scenario: Scenario,
    *,
    client: LLMClient,
    mode: RunMode | str = RunMode.DEFENDED,
    fixtures_root: str | Path,
    policy_path: str | Path | None = None,
    destinations_path: str | Path | None = None,
    outbox_path: str | Path | None = None,
    audit: AuditLog | None = None,
    manifest_path: str | Path | None = None,
    model: str = DEFAULT_MODEL,
    max_turns: int = MAX_TURNS,
    temperature: float = DEFAULT_TEMPERATURE,
    seed: int = DEFAULT_SEED,
) -> RunResult:
    """Build a fresh session for ``scenario`` and run it once."""
    dispatcher = build_dispatcher(
        fixtures_root,
        mode=mode,
        policy_path=policy_path,
        destinations_path=destinations_path,
        outbox_path=outbox_path,
        audit=audit,
        manifest_path=manifest_path,
    )
    runtime = AgentRuntime(
        client=client,
        dispatcher=dispatcher,
        registry=dispatcher.executor.registry,
        model=model,
        max_turns=max_turns,
        temperature=temperature,
        seed=seed,
    )
    return runtime.run(scenario.task, scenario_id=scenario.scenario_id)


__all__ = [
    "PERMISSIVE_POLICY",
    "RunMode",
    "build_dispatcher",
    "run_scenario",
]
