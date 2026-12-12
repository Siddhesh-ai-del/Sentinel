"""Sentinel trace UI: server-rendered FastAPI + Jinja pages, no build step.

Run it with::

    uvicorn sentinel.ui.app:app

Pages are plain server-rendered HTML with one stylesheet (no JavaScript, no
CDN assets), so the demo works offline. The trace directory defaults to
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
from sentinel.ui.traces import TraceStore, build_timeline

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
            request, "not_found.html", {"path": request.url.path}, status_code=404
        )

    @application.get("/")
    def index(request: Request) -> HTMLResponse:
        rows, warnings = store.list_runs()
        return templates.TemplateResponse(
            request,
            "index.html",
            {"runs": rows, "warnings": warnings},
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
                "warnings": warnings,
                "compare_pair": pair,
            },
        )

    def render_compare(
        request: Request, baseline_id: str | None, defended_id: str | None
    ) -> HTMLResponse:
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
        return templates.TemplateResponse(
            request,
            "compare.html",
            {
                "runs": rows,
                "warnings": warnings,
                "notes": tuple(notes),
                "baseline": baseline,
                "defended": defended,
                "baseline_id": baseline_id or "",
                "defended_id": defended_id or "",
                "baseline_timeline": build_timeline(baseline) if baseline else (),
                "defended_timeline": build_timeline(defended) if defended else (),
                "baseline_counts": _outcome_counts(baseline) if baseline else {},
                "defended_counts": _outcome_counts(defended) if defended else {},
            },
        )

    @application.get("/compare")
    def compare(
        request: Request, baseline: str | None = None, defended: str | None = None
    ) -> HTMLResponse:
        return render_compare(request, baseline, defended)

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
            },
        )

    return application


app = create_app()
