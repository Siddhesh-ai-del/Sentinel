"""Trace interface: FastAPI JSON API + static serving of the React app."""

from sentinel.ui.app import app, create_app
from sentinel.ui.traces import TraceStore

__all__ = ["TraceStore", "app", "create_app"]
