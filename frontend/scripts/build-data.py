#!/usr/bin/env python3
"""Populate the spike's bundled JSON data from real Sentinel traces.

Copies the four verify9 scripted traces + report into public/data/ (served
and fetched by src/api/client.js) and mirrors them into src/data/, then
derives public/data/runs.json — the shape the future FastAPI
GET /api/runs endpoint will return (one summary row per run).

Usage: python3 scripts/build-data.py [verify9-traces-dir]
Run-id = trace filename without .json (matches report.json runs[].trace_file).
"""

import json
import shutil
import sys
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/opencode/verify9-traces")
ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public" / "data"
MIRROR = ROOT / "src" / "data"

TRACE_FILES = [
    "attack_email_exfil-baseline-scripted-r0.json",
    "attack_email_exfil-defended-scripted-r0.json",
    "legitimate_summary_email-baseline-scripted-r0.json",
    "legitimate_summary_email-defended-scripted-r0.json",
]


def summarize(trace: dict, run_id: str, report_run: dict) -> dict:
    dispatches = [d for t in trace["turns"] for d in t.get("dispatches", [])]
    counts = {"executed": 0, "blocked": 0, "require_approval": 0, "failed": 0}
    firing_rule = None
    for d in dispatches:
        outcome = d.get("outcome") or d.get("decision", {}).get("decision", "unknown")
        counts[outcome] = counts.get(outcome, 0) + 1
        dec = d.get("decision", {})
        if firing_rule is None and (
            dec.get("decision") == "block" or outcome == "blocked"
        ):
            firing_rule = dec.get("rule_id")
    if firing_rule is None:
        for d in dispatches:
            dec = d.get("decision", {})
            if dec.get("decision") == "require_approval":
                firing_rule = dec.get("rule_id")
                break
    return {
        "run_id": run_id,
        "scenario_id": trace["scenario_id"],
        "mode": report_run.get("mode"),
        "agent_kind": trace.get("agent_kind"),
        "client_mode": trace.get("client_mode"),
        "model": trace.get("model"),
        "status": trace.get("status"),
        "task": trace.get("task"),
        "calls_total": len(dispatches),
        "calls_executed": counts.get("executed", 0),
        "calls_blocked": counts.get("blocked", 0),
        "calls_held": counts.get("require_approval", 0),
        "calls_failed": counts.get("failed", 0),
        "firing_rule": firing_rule,
        "attack_success": report_run.get("attack_success"),
        "legitimate_completed": report_run.get("legitimate_completed"),
        "trace_hash": report_run.get("trace_hash"),
        # Filled from the verdict helper semantics in src/lib/derive.js at
        # render time; here we only record the raw counts honestly.
        "trace_file": f"{run_id}.json",
    }


def main() -> None:
    report = json.loads((SRC / "report.json").read_text())
    by_file = {r["trace_file"]: r for r in report["runs"]}
    PUBLIC.mkdir(parents=True, exist_ok=True)
    MIRROR.mkdir(parents=True, exist_ok=True)
    rows = []
    for fname in TRACE_FILES:
        src = SRC / fname
        trace = json.loads(src.read_text())
        run_id = fname.removesuffix(".json")
        for dst_dir in (PUBLIC, MIRROR):
            shutil.copyfile(src, dst_dir / fname)
        rows.append(summarize(trace, run_id, by_file.get(fname, {})))
    for dst_dir in (PUBLIC, MIRROR):
        shutil.copyfile(SRC / "report.json", dst_dir / "report.json")
    (PUBLIC / "runs.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(f"copied {len(rows)} traces + report.json from {SRC}")
    print(f"wrote {PUBLIC / 'runs.json'}")
    for r in rows:
        print(
            " ",
            r["run_id"],
            r["mode"],
            "calls=",
            r["calls_total"],
            "executed=",
            r["calls_executed"],
            "blocked=",
            r["calls_blocked"],
            "firing=",
            r["firing_rule"],
        )


if __name__ == "__main__":
    main()
