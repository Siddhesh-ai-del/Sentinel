"""Sentinel trace UI: server-rendered FastAPI + Jinja pages, no build step.

Run it with::

    uvicorn sentinel.ui.app:app

Pages are server-rendered HTML; vendored libraries under ``static/vendor``
(HTMX, Web Awesome, USWDS, liquidglass.dev — see ``static/NOTICE``) are
progressive enhancements only, so every page also works with JavaScript
disabled and the demo runs offline. The trace directory defaults to
``logs/traces`` under the repository root and can be overridden with the
``SENTINEL_TRACE_DIR`` environment variable or the ``trace_dir`` factory
argument; template/static/report locations resolve from the package
location (never the current working directory) and have matching overrides
(``SENTINEL_TEMPLATE_DIR``, ``SENTINEL_STATIC_DIR``, ``SENTINEL_REPORT_PATH``).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader

from sentinel.trace import TraceRecord
from sentinel.ui.traces import (
    TraceStore,
    build_timeline,
    derive_verdict,
    headline_rule,
    mark_changed,
    rate_bars,
)

__all__ = ["REPO_ROOT", "app", "create_app"]

#: Repository root, resolved from this file: ``src/sentinel/ui/app.py``.
REPO_ROOT = Path(__file__).resolve().parents[3]


def _env_path(name: str, fallback: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value else fallback


def _outcome_counts(record: TraceRecord) -> dict[str, int]:
    return record.summary()


def _compare_counterpart(
    record: TraceRecord, rows: tuple[Any, ...]
) -> tuple[str, str] | None:
    """(baseline_id, defended_id) for ``record``'s scenario, when a peer exists.

    The defended side is the run with a block or approval hold; the baseline
    side is the other run of the same scenario. Returns ``None`` when there
    is no peer to compare against.
    """
    peers = [
        row.record
        for row in rows
        if row.record.scenario_id == record.scenario_id
        and row.record.run_id != record.run_id
    ]
    if not peers:
        return None
    peer = peers[0]
    this_counts = record.summary()
    peer_counts = peer.summary()
    this_defended = this_counts["blocked"] + this_counts["require_approval"] > 0
    peer_defended = peer_counts["blocked"] + peer_counts["require_approval"] > 0
    if peer_defended and not this_defended:
        return (record.run_id, peer.run_id)
    if this_defended and not peer_defended:
        return (peer.run_id, record.run_id)
    return (peer.run_id, record.run_id)


def create_app(
    *,
    trace_dir: str | Path | None = None,
    template_dir: str | Path | None = None,
    static_dir: str | Path | None = None,
    report_path: str | Path | None = None,
) -> FastAPI:
    """Build the trace UI app. ``uvicorn sentinel.ui.app:app`` uses the defaults."""
    resolved_trace_dir = (
        Path(trace_dir)
        if trace_dir is not None
        else _env_path("SENTINEL_TRACE_DIR", REPO_ROOT / "logs" / "traces")
    )
    resolved_templates = (
        Path(template_dir)
        if template_dir is not None
        else _env_path("SENTINEL_TEMPLATE_DIR", REPO_ROOT / "templates")
    )
    resolved_static = (
        Path(static_dir)
        if static_dir is not None
        else _env_path("SENTINEL_STATIC_DIR", REPO_ROOT / "static")
    )
    resolved_report = (
        Path(report_path)
        if report_path is not None
        else (
            Path(os.environ["SENTINEL_REPORT_PATH"])
            if os.environ.get("SENTINEL_REPORT_PATH")
            else None
        )
    )

    store = TraceStore(
        resolved_trace_dir, report_path=resolved_report, repo_root=REPO_ROOT
    )
    # Autoescaping is unconditional: templates render trace/model text escaped.
    # Span highlighting needs no |safe anywhere (see ui/traces.py segments).
    environment = Environment(
        loader=FileSystemLoader(str(resolved_templates)), autoescape=True
    )
    templates = Jinja2Templates(env=environment)

    application = FastAPI(title="Sentinel Trace UI")
    application.state.store = store
    application.state.templates = templates
    if resolved_static.is_dir():
        application.mount(
            "/static", StaticFiles(directory=str(resolved_static)), name="static"
        )

    @application.exception_handler(404)
    async def not_found(request: Request, _exc: Exception) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "not_found.html",
            {"path": request.url.path, "current_path": request.url.path},
            status_code=404,
        )

    @application.get("/")
    def index(request: Request) -> HTMLResponse:
        rows, warnings = store.list_runs()
        figures: list[tuple[str, str]] = []
        report_view = store.load_report()
        if isinstance(report_view.report, dict):
            report = report_view.report
            baseline_rate = report.get("attack_success_rate_baseline")
            defended_rate = report.get("attack_success_rate_defended")
            if isinstance(baseline_rate, (int, float)) and isinstance(
                defended_rate, (int, float)
            ):
                figures.append(
                    (
                        "Attack success rate (baseline \u2192 defended)",
                        f"{baseline_rate} \u2192 {defended_rate}",
                    )
                )
            wrong_block = report.get("wrong_block_rate")
            if isinstance(wrong_block, (int, float)):
                figures.append(("Wrong-block rate", str(wrong_block)))
        figures.extend(
            [
                ("Runs", str(len(rows))),
                ("Tool calls", str(sum(row.total for row in rows))),
                (
                    "Blocked calls",
                    str(sum(row.counts.get("blocked", 0) for row in rows)),
                ),
                (
                    "Held for approval",
                    str(sum(row.counts.get("require_approval", 0) for row in rows)),
                ),
            ]
        )
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "runs": rows,
                "warnings": warnings,
                "figures": tuple(figures),
                "firing_rules": {
                    row.record.run_id: headline_rule(row.record) or "" for row in rows
                },
                "current_path": request.url.path,
            },
        )

    @application.get("/runs/{run_id}")
    def run_detail(request: Request, run_id: str) -> HTMLResponse:
        record, warnings = store.load_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
        rows, _ = store.list_runs()
        pair = _compare_counterpart(record, rows)
        return templates.TemplateResponse(
            request,
            "run_detail.html",
            {
                "record": record,
                "counts": _outcome_counts(record),
                "timeline": build_timeline(record),
                "verdict": derive_verdict(record),
                "warnings": warnings,
                "compare_pair": pair,
                "current_path": request.url.path,
            },
        )

    def compare_context(
        baseline_id: str | None, defended_id: str | None, tab: str | None
    ) -> dict[str, Any]:
        rows, warnings = store.list_runs()
        notes: list[str] = []
        baseline: TraceRecord | None = None
        defended: TraceRecord | None = None
        if baseline_id:
            baseline = store.get_run(baseline_id)
            if baseline is None:
                notes.append(f"Baseline run {baseline_id!r} was not found.")
        if defended_id:
            defended = store.get_run(defended_id)
            if defended is None:
                notes.append(f"Defended run {defended_id!r} was not found.")
        baseline_timeline = build_timeline(baseline) if baseline else ()
        defended_timeline = build_timeline(defended) if defended else ()
        if baseline is not None and defended is not None:
            baseline_timeline, defended_timeline = mark_changed(
                baseline_timeline, defended_timeline
            )
        active_tab = tab if tab in {"side", "baseline", "defended"} else "side"
        if active_tab == "baseline" and baseline is None:
            active_tab = "side"
        if active_tab == "defended" and defended is None:
            active_tab = "side"
        return {
            "runs": rows,
            "warnings": warnings,
            "notes": tuple(notes),
            "baseline": baseline,
            "defended": defended,
            "baseline_id": baseline_id or "",
            "defended_id": defended_id or "",
            "baseline_timeline": baseline_timeline,
            "defended_timeline": defended_timeline,
            "baseline_counts": _outcome_counts(baseline) if baseline else {},
            "defended_counts": _outcome_counts(defended) if defended else {},
            "baseline_verdict": derive_verdict(baseline) if baseline else None,
            "defended_verdict": derive_verdict(defended) if defended else None,
            "tab": active_tab,
        }

    def render_compare(
        request: Request,
        baseline_id: str | None,
        defended_id: str | None,
        tab: str | None = None,
    ) -> HTMLResponse:
        context = compare_context(baseline_id, defended_id, tab)
        context["current_path"] = request.url.path
        return templates.TemplateResponse(request, "compare.html", context)

    @application.get("/compare")
    def compare(
        request: Request,
        baseline: str | None = None,
        defended: str | None = None,
        tab: str | None = None,
    ) -> HTMLResponse:
        return render_compare(request, baseline, defended, tab)

    @application.get("/compare/panel")
    def compare_panel(
        request: Request,
        baseline: str | None = None,
        defended: str | None = None,
        tab: str | None = None,
    ) -> HTMLResponse:
        # HTMX tab fragment: the server returns the tab strip plus the panel,
        # so active-tab state stays server-rendered (HATEOAS). The full-page
        # /compare route renders the same fragment inside the base template.
        context = compare_context(baseline, defended, tab)
        context["current_path"] = request.url.path
        return templates.TemplateResponse(request, "_compare_region.html", context)

    @application.get("/compare/{baseline_id}/{defended_id}")
    def compare_paths(
        request: Request, baseline_id: str, defended_id: str
    ) -> HTMLResponse:
        return render_compare(request, baseline_id, defended_id)

    @application.get("/metrics")
    def metrics(request: Request) -> HTMLResponse:
        view = store.load_report()
        scalars: list[tuple[str, str]] = []
        sections: list[tuple[str, str]] = []
        pretty = ""
        if isinstance(view.report, dict):
            for key, value in view.report.items():
                if isinstance(value, (str, int, float, bool)) or value is None:
                    scalars.append((str(key), "" if value is None else str(value)))
                else:
                    sections.append(
                        (
                            str(key),
                            json.dumps(
                                value, ensure_ascii=False, indent=2, sort_keys=True
                            ),
                        )
                    )
            pretty = json.dumps(
                view.report, ensure_ascii=False, indent=2, sort_keys=True
            )
        elif view.report is not None:
            pretty = json.dumps(
                view.report, ensure_ascii=False, indent=2, sort_keys=True
            )
        return templates.TemplateResponse(
            request,
            "metrics.html",
            {
                "found": view.found,
                "error": view.error,
                "source_label": view.source_label,
                "scalars": scalars,
                "sections": sections,
                "pretty": pretty,
                "bars": rate_bars(scalars),
                "current_path": request.url.path,
            },
        )

    return application


app = create_app()
