"""Sentinel trace UI: FastAPI JSON API + the committed React build.

Run it with::

    uvicorn sentinel.ui.app:app

The browser app lives in ``frontend/`` (Vite + React; see
``frontend/README.md``). Its production ``dist/`` is **committed** and
served here as static files — Node is build-time only and the demo runs
offline with no runtime CDN fetches. The trace directory defaults to
``logs/traces`` under the repository root and can be overridden with the
``SENTINEL_TRACE_DIR`` environment variable or the ``trace_dir`` factory
argument; the frontend dist resolves from the repository root likewise and
can be overridden with ``SENTINEL_FRONTEND_DIST`` (or the ``frontend_dist``
factory argument), and the report location with ``SENTINEL_REPORT_PATH``.

API contract (consumed by ``frontend/src/api/client.js``):

- ``GET /api/runs`` — ledger summary rows (the former bundled
  ``runs.json`` shape), derived from :class:`TraceStore`.
- ``GET /api/runs/{run_id}`` — the run's verbatim RunTrace JSON dict via
  the store's confined/sanitized lookup; unknown/unsafe ids are a JSON 404.
- ``GET /api/report`` — the parsed eval ``report.json``, or a JSON 404
  when absent (the client renders its empty state from the error).

Every other GET path serves the SPA shell (``dist/index.html``) so deep
links such as ``/runs/{id}``, ``/compare`` and ``/metrics`` work; unknown
``/api/*`` paths always return a JSON 404, never the shell.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sentinel.ui.traces import TraceStore

__all__ = ["REPO_ROOT", "app", "create_app"]

#: Repository root, resolved from this file: ``src/sentinel/ui/app.py``.
REPO_ROOT = Path(__file__).resolve().parents[3]


def _env_path(name: str, fallback: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value else fallback


def _json_404(detail: str) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": detail})


def create_app(
    *,
    trace_dir: str | Path | None = None,
    frontend_dist: str | Path | None = None,
    report_path: str | Path | None = None,
    template_dir: str | Path | None = None,
    static_dir: str | Path | None = None,
) -> FastAPI:
    """Build the trace UI app. ``uvicorn sentinel.ui.app:app`` uses the defaults.

    ``template_dir``/``static_dir`` are accepted for backwards compatibility
    with the former Jinja app and ignored: pages are no longer
    server-rendered.
    """
    _ = (template_dir, static_dir)  # legacy Jinja params, intentionally unused
    resolved_trace_dir = (
        Path(trace_dir)
        if trace_dir is not None
        else _env_path("SENTINEL_TRACE_DIR", REPO_ROOT / "logs" / "traces")
    )
    resolved_dist = (
        Path(frontend_dist)
        if frontend_dist is not None
        else _env_path("SENTINEL_FRONTEND_DIST", REPO_ROOT / "frontend" / "dist")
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

    application = FastAPI(title="Sentinel Trace UI")
    application.state.store = store
    application.state.frontend_dist = resolved_dist

    # -- JSON API -----------------------------------------------------------

    @application.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        return list(store.list_run_summaries())

    @application.get("/api/runs/{run_id}")
    def run_detail(run_id: str) -> dict[str, Any]:
        payload = store.load_run_dict(run_id)
        if payload is None:
            raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
        return payload

    @application.get("/api/report")
    def report() -> Any:
        view = store.load_report()
        if not view.found:
            raise HTTPException(status_code=404, detail="report not found")
        if view.error is not None:
            raise HTTPException(
                status_code=404,
                detail=f"report could not be loaded: {view.error}",
            )
        return view.report

    @application.get("/api/{rest:path}")
    def api_not_found(rest: str) -> JSONResponse:
        return _json_404(f"unknown API path {('/api/' + rest)!r}")

    # -- SPA serving --------------------------------------------------------

    index_html = resolved_dist / "index.html"
    assets_dir = resolved_dist / "assets"
    if assets_dir.is_dir():
        application.mount(
            "/assets", StaticFiles(directory=str(assets_dir)), name="assets"
        )

    @application.get("/favicon.svg")
    def favicon() -> Any:
        candidate = resolved_dist / "favicon.svg"
        if candidate.is_file():
            return FileResponse(str(candidate), media_type="image/svg+xml")
        return _json_404("favicon not found")

    @application.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> Any:
        # Unknown /api/* must never receive the SPA shell.
        if full_path == "api" or full_path.startswith("api/"):
            return _json_404(f"unknown API path {('/' + full_path)!r}")
        # A real file inside dist (e.g. /favicon.svg handled above, or any
        # other public asset) is served directly; anything else is a client
        # route, so hand it the shell and let the router in the browser
        # render the page (or the React 404 view).
        if full_path:
            candidate = (resolved_dist / full_path).resolve()
            dist_root = resolved_dist.resolve()
            if candidate.is_relative_to(dist_root) and candidate.is_file():
                return FileResponse(str(candidate))
        if index_html.is_file():
            return FileResponse(str(index_html), media_type="text/html")
        return _json_404("frontend build not found (run: npm run build)")

    return application


app = create_app()
