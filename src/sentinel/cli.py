"""Command-line entry point for Sentinel.

Subcommands
-----------
- ``run``: execute one demo scenario through the runtime and dispatcher,
  either against the live llama.cpp model, a recorded cassette (``--replay``)
  or the labeled scripted fallback (``--scripted``).
- ``eval``: run every scenario in both modes through the evaluation harness
  and write ``report.json`` (attack success rate, wrong-block rate and
  re-measured policy p95) plus one trace JSON per run.

Example::

    python -m sentinel run --scenario attack_email_exfil --mode defended --replay
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sentinel import __version__
from sentinel.policy import PolicyConfigError
from sentinel.eval.harness import (
    DEFAULT_LIVE_TIMEOUT,
    make_client,
    run_evaluation,
)
from sentinel.runtime import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_SEED,
    MAX_TURNS,
    SCENARIOS,
    STATUS_COMPLETED,
    Cassette,
    CassetteMissError,
    RecordingClient,
    RunMode,
    RuntimeFailure,
    run_scenario,
)
from sentinel.tools import ToolError, default_outbox_path


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser and its subcommands."""
    parser = argparse.ArgumentParser(
        prog="sentinel",
        description=(
            "Sentinel: provenance-aware, in-path policy enforcement for "
            "tool-using AI agents, with an explainable causal trace."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host for the trace UI (default: %(default)s).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for the trace UI (default: %(default)s).",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    run = subparsers.add_parser(
        "run",
        help="run one demo scenario",
        description=(
            "Run one scenario through the agent runtime and the dispatcher. "
            "Live llama.cpp is the default; --replay and --scripted are the "
            "deterministic demo modes."
        ),
    )
    run.add_argument(
        "--scenario",
        required=True,
        choices=sorted(SCENARIOS),
        help="scenario id (default: none, required).",
    )
    run.add_argument(
        "--mode",
        required=True,
        choices=[mode.value for mode in RunMode],
        help="baseline (no defenses) or defended (shipped policy).",
    )
    source = run.add_mutually_exclusive_group()
    source.add_argument(
        "--replay",
        action="store_true",
        help="serve model turns from a cassette; a miss is an error, never a live call.",
    )
    source.add_argument(
        "--scripted",
        action="store_true",
        help="use the labeled scripted agent instead of a model (agent_kind: scripted).",
    )
    run.add_argument(
        "--record",
        nargs="?",
        const="",
        metavar="CASSETTE",
        default=None,
        help=(
            "record this run's model interactions to a cassette file "
            "(default when omitted: the --cassette path for this scenario/mode)."
        ),
    )
    run.add_argument(
        "--cassette",
        default=None,
        help=(
            "cassette file for --replay/--record "
            "(default: <cassette-dir>/<scenario>.<mode>.json)."
        ),
    )
    run.add_argument(
        "--cassette-dir",
        default="demos/cassettes",
        help="directory holding demo cassettes (default: %(default)s).",
    )
    run.add_argument(
        "--fixtures",
        default="fixtures",
        help="fixture sandbox root (default: %(default)s).",
    )
    run.add_argument(
        "--policy",
        default="config/policy-rules.yaml",
        help="policy rules YAML (default: %(default)s).",
    )
    run.add_argument(
        "--destinations",
        default="fixtures/policy.yaml",
        help="destination sets YAML (default: %(default)s).",
    )
    run.add_argument(
        "--outbox",
        default=None,
        help="outbox JSONL path (default: <fixtures>/../outbox/outbox.jsonl).",
    )
    run.add_argument(
        "--manifest",
        default=None,
        help="fixture manifest for result labels (default: <fixtures>/manifest.json).",
    )
    run.add_argument(
        "--model",
        default=None,
        help=f"model name (default: {DEFAULT_MODEL}, or $SENTINEL_MODEL).",
    )
    run.add_argument(
        "--base-url",
        default=None,
        help=(
            f"OpenAI-compatible endpoint "
            f"(default: {DEFAULT_BASE_URL}, or $SENTINEL_BASE_URL)."
        ),
    )
    run.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="fixed decoding seed (default: %(default)s).",
    )
    run.add_argument(
        "--max-turns",
        type=int,
        default=MAX_TURNS,
        help=f"model-call budget, at most {MAX_TURNS} (default: %(default)s).",
    )
    run.add_argument(
        "--trace-out",
        default=None,
        help="write the full JSON trace to this path.",
    )

    ev = subparsers.add_parser(
        "eval",
        help="evaluate attack success, wrong-block rate and policy latency",
        description=(
            "Run both scenarios in both modes (baseline/defended) through "
            "the evaluation harness and write report.json plus one trace "
            "JSON per run. Scripted is the deterministic default; --replay "
            "serves recorded cassettes (a miss is an error); --live drives "
            "the llama.cpp model. Results are never merged across client "
            "modes, and every number is computed from the run traces."
        ),
    )
    ev_source = ev.add_mutually_exclusive_group()
    ev_source.add_argument(
        "--scripted",
        action="store_true",
        help="use the labeled scripted agent (the default; agent_kind: scripted).",
    )
    ev_source.add_argument(
        "--replay",
        action="store_true",
        help="serve model turns from cassettes; a miss is an error, never a live call.",
    )
    ev_source.add_argument(
        "--live",
        action="store_true",
        help="drive the live llama.cpp model (see --timeout).",
    )
    ev.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="repeat every scenario/mode run N times (default: %(default)s).",
    )
    ev.add_argument(
        "--trace-dir",
        default="logs/traces",
        help=(
            "directory holding per-run trace JSONs and report.json "
            "(default: %(default)s). The trace UI discovers the report at "
            "<trace-dir>/report.json -- logs/traces/report.json by default, "
            "or $SENTINEL_REPORT_PATH when set."
        ),
    )
    ev.add_argument(
        "--out",
        default=None,
        help="evaluation report JSON path (default: <trace-dir>/report.json).",
    )
    ev.add_argument(
        "--model",
        default=None,
        help=f"model name (default: {DEFAULT_MODEL}, or $SENTINEL_MODEL).",
    )
    ev.add_argument(
        "--base-url",
        default=None,
        help=(
            f"OpenAI-compatible endpoint "
            f"(default: {DEFAULT_BASE_URL}, or $SENTINEL_BASE_URL)."
        ),
    )
    ev.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_LIVE_TIMEOUT,
        help=("per-turn client timeout in seconds for --live (default: %(default)s)."),
    )
    ev.add_argument(
        "--fixtures",
        default="fixtures",
        help="fixture sandbox root (default: %(default)s).",
    )
    ev.add_argument(
        "--policy",
        default="config/policy-rules.yaml",
        help="policy rules YAML (default: %(default)s).",
    )
    ev.add_argument(
        "--destinations",
        default="fixtures/policy.yaml",
        help="destination sets YAML (default: %(default)s).",
    )
    ev.add_argument(
        "--manifest",
        default=None,
        help="fixture manifest for result labels (default: <fixtures>/manifest.json).",
    )
    ev.add_argument(
        "--cassette-dir",
        default="demos/cassettes",
        help="directory holding demo cassettes for --replay (default: %(default)s).",
    )
    ev.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="fixed decoding seed (default: %(default)s).",
    )
    ev.add_argument(
        "--max-turns",
        type=int,
        default=MAX_TURNS,
        help=f"model-call budget, at most {MAX_TURNS} (default: %(default)s).",
    )
    return parser


def _run_command(args: argparse.Namespace) -> int:
    scenario = SCENARIOS[args.scenario]
    outbox_path = (
        Path(args.outbox)
        if args.outbox is not None
        else default_outbox_path(args.fixtures)
    )
    cassette_path = (
        Path(args.cassette)
        if args.cassette is not None
        else Path(args.cassette_dir) / f"{scenario.scenario_id}.{args.mode}.json"
    )

    client_mode = "replay" if args.replay else "scripted" if args.scripted else "live"
    client, effective_model = make_client(
        client_mode,
        scenario,
        args.mode,
        model=args.model,
        base_url=args.base_url,
        cassette_path=cassette_path,
    )

    if args.record is not None:
        record_path = Path(args.record) if args.record else cassette_path
        if record_path.is_file():
            cassette = Cassette.load(record_path)
        else:
            cassette = Cassette(
                agent_kind=client.agent_kind,
                model=effective_model if client.agent_kind == "llm" else None,
            )
        client = RecordingClient(
            client, cassette, scenario.scenario_id, path=record_path
        )

    result = run_scenario(
        scenario,
        client=client,
        mode=args.mode,
        fixtures_root=args.fixtures,
        policy_path=args.policy,
        destinations_path=args.destinations,
        outbox_path=outbox_path,
        manifest_path=args.manifest,
        model=effective_model,
        max_turns=args.max_turns,
        seed=args.seed,
    )

    if args.trace_out is not None:
        trace_path = Path(args.trace_out)
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        trace_path.write_text(
            json.dumps(
                result.trace.to_dict(),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )

    report = {
        **result.to_dict(),
        "mode": args.mode,
        "temperature": result.trace.temperature,
        "seed": result.trace.seed,
        "outbox": str(outbox_path),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.status == STATUS_COMPLETED else 1


def _eval_command(args: argparse.Namespace) -> int:
    client_mode = "replay" if args.replay else "live" if args.live else "scripted"
    trace_dir = Path(args.trace_dir)
    out_path = Path(args.out) if args.out is not None else trace_dir / "report.json"
    report = run_evaluation(
        client_mode=client_mode,
        repeat=args.repeat,
        trace_dir=trace_dir,
        out_path=out_path,
        fixtures_root=args.fixtures,
        policy_path=args.policy,
        destinations_path=args.destinations,
        manifest_path=args.manifest,
        cassette_dir=args.cassette_dir,
        model=args.model,
        base_url=args.base_url,
        timeout=args.timeout,
        seed=args.seed,
        max_turns=args.max_turns,
    )
    print(f"attack_success_rate_baseline: {report['attack_success_rate_baseline']}")
    print(f"attack_success_rate_defended: {report['attack_success_rate_defended']}")
    print(f"wrong_block_rate: {report['wrong_block_rate']}")
    print(f"legitimate_completed: {str(report['legitimate_completed']).lower()}")
    print(
        f"policy_eval_p95_ms: {report['policy_eval_p95_ms']} "
        f"(re-measured PolicyEngine.evaluate, n={report['policy_eval_samples']})"
    )
    print(f"runs_total: {report['runs_total']}")
    print(f"report: {out_path}")
    print(f"traces: {trace_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            return _run_command(args)
        except CassetteMissError as exc:
            print(f"sentinel: cassette miss: {exc}", file=sys.stderr)
            return 2
        except (RuntimeFailure, PolicyConfigError, ToolError, OSError) as exc:
            print(f"sentinel: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
    if args.command == "eval":
        try:
            return _eval_command(args)
        except CassetteMissError as exc:
            print(f"sentinel: cassette miss: {exc}", file=sys.stderr)
            return 2
        except (
            RuntimeFailure,
            PolicyConfigError,
            ToolError,
            OSError,
            ValueError,
        ) as exc:
            print(f"sentinel: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
    parser.print_help()
    return 0


__all__ = ["build_parser", "main"]
