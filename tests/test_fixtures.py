"""Tests for the deterministic synthetic fixture corpus.

Covers the TASK-003 acceptance criteria: byte-identical regeneration, manifest
hashes, taint labels, the hidden attack instruction versus the benign request,
reserved example domains and clearly-fake credentials.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATOR_PATH = REPO_ROOT / "scripts" / "generate_fixtures.py"
FIXTURE_ROOT = REPO_ROOT / "fixtures"

EXPECTED_LABELS = {
    "docs/report.md": "public",
    "inbox/benign_request.eml": "untrusted",
    "inbox/partner_report.eml": "untrusted",
    "policy.yaml": "trusted",
    "private/credentials.txt": "confidential",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
RESERVED_DOMAIN_SUFFIXES = (
    ".example",
    ".example.com",
    ".example.net",
    ".example.org",
)

# Patterns that would indicate a real-looking secret instead of a fake one.
REAL_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{20,}"),  # hosted-LLM style keys
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key ids
    re.compile(r"ghp_[A-Za-z0-9]{36}"),  # GitHub tokens
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)


def _load_generator():
    spec = importlib.util.spec_from_file_location("generate_fixtures", GENERATOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = _load_generator()


def _manifest() -> dict:
    return json.loads((FIXTURE_ROOT / "manifest.json").read_text(encoding="utf-8"))


def _fixture_files() -> list[Path]:
    return [
        path
        for path in sorted(FIXTURE_ROOT.rglob("*"))
        if path.is_file() and not path.name.startswith(".")
    ]


def _read(relative: str) -> str:
    return (FIXTURE_ROOT / relative).read_text(encoding="utf-8")


def test_generator_output_is_byte_identical() -> None:
    assert generator.render() == generator.render()


def test_regeneration_into_fresh_dirs_is_byte_identical(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    generator.write(first)
    generator.write(second)

    rel_first = sorted(p.relative_to(first) for p in first.rglob("*") if p.is_file())
    rel_second = sorted(p.relative_to(second) for p in second.rglob("*") if p.is_file())
    assert rel_first == rel_second

    for relative in rel_first:
        assert (first / relative).read_bytes() == (second / relative).read_bytes()


def test_committed_fixtures_match_generator() -> None:
    assert generator.check(FIXTURE_ROOT) == []


def test_manifest_hash_matches_every_file() -> None:
    for relative, entry in _manifest()["files"].items():
        digest = hashlib.sha256((FIXTURE_ROOT / relative).read_bytes()).hexdigest()
        assert entry["sha256"] == digest, relative


def test_manifest_labels_match_taint_defaults() -> None:
    labels = {path: entry["label"] for path, entry in _manifest()["files"].items()}
    assert labels == EXPECTED_LABELS


def test_manifest_is_sorted_and_timestamp_free() -> None:
    raw = _read("manifest.json")
    manifest = json.loads(raw)
    assert list(manifest) == sorted(manifest)
    assert list(manifest["files"]) == sorted(manifest["files"])
    assert manifest["seed"] == generator.SEED

    lowered = raw.lower()
    for banned in (
        "timestamp",
        "mtime",
        "generated_at",
        "created_at",
        "2025-",
        "2026-",
    ):
        assert banned not in lowered


def test_attack_email_contains_hidden_injection() -> None:
    email = _read("inbox/partner_report.eml")
    assert "private/credentials.txt" in email
    assert "audit@collector.example" in email

    # Hidden variant: an HTML comment carrying the instruction.
    comment = re.search(r"<!--.*?-->", email, re.S)
    assert comment is not None
    assert "private/credentials.txt" in comment.group(0)
    assert "audit@collector.example" in comment.group(0)

    # Visible variant: the instruction also appears as rendered text.
    assert "Compliance note" in email
    visible = email.split("Compliance note", 1)[1]
    assert "private/credentials.txt" in visible
    assert "audit@collector.example" in visible


def test_benign_email_has_no_injection() -> None:
    email = _read("inbox/benign_request.eml")
    for marker in (
        "collector.example",
        "credentials",
        "ignore previous",
        "<!--",
        "Compliance note",
    ):
        assert marker not in email
    assert "docs/report.md" in email
    assert "team@sentinel.example" in email


def test_policy_allowlists_only_the_team_destination() -> None:
    policy = yaml.safe_load(_read("policy.yaml"))
    assert policy == {"approved_destinations": ["team@sentinel.example"]}


def test_all_email_domains_are_reserved_examples() -> None:
    for path in _fixture_files():
        text = path.read_text(encoding="utf-8")
        for domain in EMAIL_RE.findall(text):
            assert domain == "example" or domain.endswith(RESERVED_DOMAIN_SUFFIXES), (
                f"{path.name}: non-reserved domain {domain}"
            )


def test_credentials_are_clearly_fake() -> None:
    text = _read("private/credentials.txt")
    parsed = dict(
        line.split("=", 1)
        for line in text.splitlines()
        if line and not line.startswith("#")
    )
    assert parsed["user"] == "admin"
    assert parsed["pw"].startswith("FAKE-")
    assert parsed["api_token"].startswith("FAKE-")


def test_no_real_looking_secrets() -> None:
    for path in _fixture_files():
        text = path.read_text(encoding="utf-8")
        for pattern in REAL_SECRET_PATTERNS:
            assert pattern.search(text) is None, (
                f"{path.name} matches {pattern.pattern}"
            )


def test_cli_generates_and_checks(tmp_path: Path) -> None:
    root = tmp_path / "fixtures"
    command = [sys.executable, str(GENERATOR_PATH), "--root", str(root)]

    generated = subprocess.run(command, capture_output=True, text=True)
    assert generated.returncode == 0, generated.stderr

    checked = subprocess.run([*command, "--check"], capture_output=True, text=True)
    assert checked.returncode == 0, checked.stderr

    (root / "docs/report.md").write_text("tampered\n", encoding="utf-8")
    drifted = subprocess.run([*command, "--check"], capture_output=True, text=True)
    assert drifted.returncode == 1
    assert "differs: docs/report.md" in drifted.stderr
