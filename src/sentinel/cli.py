"""Command-line entry point for Sentinel.

The scaffold only exposes ``--help``/``--version`` and the trace-UI bind
options. Subcommands (serve, demo, replay, eval) land with the runtime tasks.
"""

from __future__ import annotations

import argparse

from sentinel import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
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
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and return a process exit code."""
    build_parser().parse_args(argv)
    return 0
