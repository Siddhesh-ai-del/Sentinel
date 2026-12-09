"""Smoke tests: the package imports, exposes a version and a working CLI."""

from __future__ import annotations

import re

import pytest

import sentinel
from sentinel import eval, policy, provenance, runtime, tools, trace, ui
from sentinel.cli import main


def test_version_is_a_version_string() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+([.-].+)?", sentinel.__version__)


def test_subpackages_are_importable() -> None:
    modules = (runtime, provenance, policy, tools, trace, eval, ui)
    assert [module.__name__ for module in modules] == [
        "sentinel.runtime",
        "sentinel.provenance",
        "sentinel.policy",
        "sentinel.tools",
        "sentinel.trace",
        "sentinel.eval",
        "sentinel.ui",
    ]


def test_cli_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    assert "usage: sentinel" in capsys.readouterr().out
