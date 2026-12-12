"""Trace interface: FastAPI routes and Jinja templates (server-rendered)."""

from sentinel.ui.app import app, create_app
from sentinel.ui.traces import TraceStore

__all__ = ["TraceStore", "app", "create_app"]
