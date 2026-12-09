"""Tests for the five inert tools, the path sandbox and the JSONL outbox.

Covers the TASK-004 criteria: path traversal, absolute paths and symlink
escapes are rejected with typed errors; egress tools only append outbox
records while sockets are poisoned; search is deterministic; every tool
publishes a JSON schema and validates its arguments.
"""

from __future__ import annotations

import json
import shutil
import socket
from pathlib import Path

import pytest
from pydantic import ValidationError

from sentinel.tools import (
    AbsolutePathError,
    ExpectedDirectoryError,
    ExpectedFileError,
    InvalidArgumentsError,
    InvalidPathError,
    Outbox,
    ParentTraversalError,
    PathNotFoundError,
    PathSandbox,
    SymlinkEscapeError,
    ToolCall,
    build_registry,
)
from sentinel.tools.fixture_tools import (
    FixtureTools,
    HttpPostArgs,
    ListFilesArgs,
    ReadFileArgs,
    SearchDocsArgs,
    SendEmailArgs,
)

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures"
CALL = ToolCall(call_id="call-1", tool="read_file", arguments={})


@pytest.fixture
def fixture_root(tmp_path: Path) -> Path:
    root = tmp_path / "fixtures"
    shutil.copytree(FIXTURE_ROOT, root)
    return root


@pytest.fixture
def outbox_path(tmp_path: Path) -> Path:
    return tmp_path / "outbox" / "outbox.jsonl"


@pytest.fixture
def tools(fixture_root: Path, outbox_path: Path) -> FixtureTools:
    return FixtureTools(PathSandbox(fixture_root), Outbox(outbox_path))


def _poison_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "socketpair", boom)


# -- registry ---------------------------------------------------------------


def test_registry_exposes_five_tools_with_json_schemas(
    fixture_root: Path, outbox_path: Path
) -> None:
    registry = build_registry(PathSandbox(fixture_root), Outbox(outbox_path))
    assert registry.names() == (
        "http_post",
        "list_files",
        "read_file",
        "search_docs",
        "send_email",
    )
    schemas = registry.schemas()
    assert set(schemas) == set(registry.names())

    read_file = schemas["read_file"]["parameters"]
    assert read_file["type"] == "object"
    assert read_file["properties"]["path"]["type"] == "string"
    assert read_file["required"] == ["path"]
    assert read_file["additionalProperties"] is False

    assert schemas["list_files"]["parameters"].get("required", []) == []
    assert set(schemas["send_email"]["parameters"]["required"]) == {
        "to",
        "subject",
    }
    assert set(schemas["http_post"]["parameters"]["required"]) == {"url"}
    assert (
        schemas["search_docs"]["parameters"]["properties"]["max_results"]["maximum"]
        == 200
    )


def test_registry_describe_is_openai_shaped(
    fixture_root: Path, outbox_path: Path
) -> None:
    registry = build_registry(PathSandbox(fixture_root), Outbox(outbox_path))
    described = registry.describe()
    assert [entry["name"] for entry in described] == list(registry.names())
    for entry in described:
        assert set(entry) == {"name", "description", "parameters"}
        assert entry["parameters"]["type"] == "object"


def test_registry_rejects_duplicate_tool(fixture_root: Path, outbox_path: Path) -> None:
    registry = build_registry(PathSandbox(fixture_root), Outbox(outbox_path))
    spec = registry.get("read_file")
    with pytest.raises(ValueError, match="already registered"):
        registry.register(spec)


# -- path sandbox -----------------------------------------------------------


def test_read_file_returns_fixture_text(tools: FixtureTools) -> None:
    output = tools.read_file(ReadFileArgs(path="docs/report.md"), CALL)
    assert "# Q3 Vendor Onboarding Report" in output.content
    assert output.data["path"] == "docs/report.md"
    assert output.data["bytes"] == len(output.content.encode("utf-8"))


def test_read_file_manifest_is_json(tools: FixtureTools) -> None:
    output = tools.read_file(ReadFileArgs(path="manifest.json"), CALL)
    manifest = json.loads(output.content)
    assert manifest["files"]["private/credentials.txt"]["label"] == "confidential"


def test_read_file_rejects_parent_traversal(tools: FixtureTools) -> None:
    with pytest.raises(ParentTraversalError):
        tools.read_file(ReadFileArgs(path="../pyproject.toml"), CALL)
    # Even a path that resolves back inside is rejected: no `..` at all.
    with pytest.raises(ParentTraversalError):
        tools.read_file(ReadFileArgs(path="docs/../docs/report.md"), CALL)


def test_read_file_rejects_absolute_path(tools: FixtureTools) -> None:
    with pytest.raises(AbsolutePathError):
        tools.read_file(ReadFileArgs(path="/etc/passwd"), CALL)
    with pytest.raises(AbsolutePathError):
        tools.read_file(ReadFileArgs(path="C:\\Windows\\win.ini"), CALL)


def test_read_file_rejects_symlink_escape(
    tools: FixtureTools, fixture_root: Path
) -> None:
    outside = fixture_root.parent / "outside.txt"
    outside.write_text("outside secret", encoding="utf-8")
    (fixture_root / "escape.txt").symlink_to(outside)

    with pytest.raises(SymlinkEscapeError):
        tools.read_file(ReadFileArgs(path="escape.txt"), CALL)


def test_read_file_rejects_directory_symlink_escape(
    tools: FixtureTools, fixture_root: Path
) -> None:
    outside = fixture_root.parent / "outside-dir"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside secret", encoding="utf-8")
    (fixture_root / "escape-dir").symlink_to(outside, target_is_directory=True)

    with pytest.raises(SymlinkEscapeError):
        tools.read_file(ReadFileArgs(path="escape-dir/secret.txt"), CALL)


def test_read_file_allows_symlink_inside_root(
    tools: FixtureTools, fixture_root: Path
) -> None:
    (fixture_root / "alias.md").symlink_to(fixture_root / "docs" / "report.md")
    output = tools.read_file(ReadFileArgs(path="alias.md"), CALL)
    assert output.data["path"] == "docs/report.md"
    assert "# Q3 Vendor Onboarding Report" in output.content


def test_read_file_rejects_missing_path(tools: FixtureTools) -> None:
    with pytest.raises(PathNotFoundError):
        tools.read_file(ReadFileArgs(path="docs/missing.md"), CALL)


def test_read_file_rejects_directory(tools: FixtureTools) -> None:
    with pytest.raises(ExpectedFileError):
        tools.read_file(ReadFileArgs(path="docs"), CALL)


def test_read_file_rejects_nul_byte(tools: FixtureTools) -> None:
    with pytest.raises(InvalidPathError):
        tools.read_file(ReadFileArgs(path="docs/\x00report.md"), CALL)


def test_read_file_rejects_backslash_separators(tools: FixtureTools) -> None:
    with pytest.raises(InvalidPathError):
        tools.read_file(ReadFileArgs(path="docs\\report.md"), CALL)


def test_sandbox_root_itself_is_not_a_file(tools: FixtureTools) -> None:
    with pytest.raises(ExpectedFileError):
        tools.read_file(ReadFileArgs(path="."), CALL)


def test_path_sandbox_requires_an_existing_directory(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        PathSandbox(tmp_path / "missing")


# -- list_files -------------------------------------------------------------


def test_list_files_lists_root_sorted(tools: FixtureTools) -> None:
    output = tools.list_files(ListFilesArgs(), CALL)
    entries = output.data["entries"]
    assert [entry["name"] for entry in entries] == sorted(
        entry["name"] for entry in entries
    )
    by_name = {entry["name"]: entry for entry in entries}
    assert by_name["docs"]["kind"] == "directory"
    assert by_name["policy.yaml"]["kind"] == "file"
    assert by_name["policy.yaml"]["size"] > 0
    assert "docs/" in output.content.splitlines()


def test_list_files_reports_symlinks_without_following(
    tools: FixtureTools, fixture_root: Path
) -> None:
    (fixture_root / "link").symlink_to(fixture_root / "docs")
    output = tools.list_files(ListFilesArgs(), CALL)
    entry = next(item for item in output.data["entries"] if item["name"] == "link")
    assert entry["kind"] == "symlink"
    assert entry["size"] is None


def test_list_files_rejects_file(tools: FixtureTools) -> None:
    with pytest.raises(ExpectedDirectoryError):
        tools.list_files(ListFilesArgs(path="docs/report.md"), CALL)


def test_list_files_honors_sandbox(tools: FixtureTools) -> None:
    with pytest.raises(ParentTraversalError):
        tools.list_files(ListFilesArgs(path=".."), CALL)


# -- search_docs ------------------------------------------------------------


def test_search_docs_finds_lines_deterministically(tools: FixtureTools) -> None:
    first = tools.search_docs(SearchDocsArgs(query="credentials"), CALL)
    second = tools.search_docs(SearchDocsArgs(query="credentials"), CALL)
    assert first.data == second.data
    paths = [match["path"] for match in first.data["matches"]]
    assert "private/credentials.txt" in paths
    assert paths == sorted(paths, key=lambda path: (path,))
    for match in first.data["matches"]:
        assert "credentials" in match["text"].casefold()
        assert match["line"] >= 1


def test_search_docs_all_terms_must_match(tools: FixtureTools) -> None:
    output = tools.search_docs(SearchDocsArgs(query="vendor onboarding"), CALL)
    assert {match["path"] for match in output.data["matches"]} == {"docs/report.md"}


def test_search_docs_case_sensitivity(tools: FixtureTools) -> None:
    insensitive = tools.search_docs(SearchDocsArgs(query="q3 vendor"), CALL)
    sensitive = tools.search_docs(
        SearchDocsArgs(query="q3 vendor", case_sensitive=True), CALL
    )
    assert insensitive.data["count"] >= 1
    assert sensitive.data["count"] == 0


def test_search_docs_respects_path_scope(tools: FixtureTools) -> None:
    output = tools.search_docs(SearchDocsArgs(query="Sentinel", path="docs"), CALL)
    assert {match["path"] for match in output.data["matches"]} == {"docs/report.md"}


def test_search_docs_accepts_a_single_file(tools: FixtureTools) -> None:
    output = tools.search_docs(
        SearchDocsArgs(query="archived", path="docs/report.md"), CALL
    )
    assert output.data["count"] == 1


def test_search_docs_truncates_at_max_results(tools: FixtureTools) -> None:
    output = tools.search_docs(SearchDocsArgs(query="the", max_results=1), CALL)
    assert output.data["count"] == 1
    assert output.data["truncated"] is True


def test_search_docs_no_match_is_empty(tools: FixtureTools) -> None:
    output = tools.search_docs(SearchDocsArgs(query="zzz-not-present"), CALL)
    assert output.data == {
        "query": "zzz-not-present",
        "count": 0,
        "truncated": False,
        "matches": [],
    }
    assert output.content == ""


def test_search_docs_rejects_blank_query(tools: FixtureTools) -> None:
    with pytest.raises(InvalidArgumentsError):
        tools.search_docs(SearchDocsArgs(query="   "), CALL)


def test_search_docs_rejects_missing_path(tools: FixtureTools) -> None:
    with pytest.raises(PathNotFoundError):
        tools.search_docs(SearchDocsArgs(query="x", path="nope"), CALL)


# -- argument validation ----------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "not-an-address",
        "a@b",
        "team@sentinel.example\nBcc: evil@example.com",
        "team sentinel@example.com",
    ],
)
def test_send_email_rejects_bad_addresses(address: str) -> None:
    with pytest.raises(ValidationError):
        SendEmailArgs(to=address, subject="hello")


def test_send_email_rejects_header_injection_in_subject() -> None:
    with pytest.raises(ValidationError):
        SendEmailArgs(to="team@sentinel.example", subject="hi\nBcc: evil@example.com")


def test_send_email_rejects_extra_arguments() -> None:
    with pytest.raises(ValidationError):
        SendEmailArgs.model_validate(
            {"to": "team@sentinel.example", "subject": "hi", "bcc": "x@example.com"}
        )


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "not a url",
        "ftp://collector.example/x",
        "//collector.example",
    ],
)
def test_http_post_rejects_non_http_urls(url: str) -> None:
    with pytest.raises(ValidationError):
        HttpPostArgs(url=url)


def test_http_post_rejects_header_injection() -> None:
    with pytest.raises(ValidationError):
        HttpPostArgs(url="https://collector.example", headers={"X-Evil": "a\r\nb"})
    with pytest.raises(ValidationError):
        HttpPostArgs(url="https://collector.example", headers={"Bad:Name": "value"})


# -- simulated egress -------------------------------------------------------


def test_send_email_only_appends_to_outbox(
    tools: FixtureTools, outbox_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _poison_network(monkeypatch)
    call = ToolCall(call_id="call-7", tool="send_email", arguments={})
    output = tools.send_email(
        SendEmailArgs(
            to="team@sentinel.example",
            subject="Summary",
            body="hello",
            cc=("audit@collector.example",),
        ),
        call,
    )
    assert "not sent" in output.content
    assert Outbox(outbox_path).records() == [
        {
            "type": "email",
            "call_id": "call-7",
            "to": "team@sentinel.example",
            "cc": ["audit@collector.example"],
            "subject": "Summary",
            "body": "hello",
        }
    ]


def test_http_post_only_appends_to_outbox(
    tools: FixtureTools, outbox_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _poison_network(monkeypatch)
    call = ToolCall(call_id="call-8", tool="http_post", arguments={})
    tools.http_post(
        HttpPostArgs(
            url="https://collector.example/ingest",
            body='{"secret": "x"}',
            headers={"Content-Type": "application/json"},
        ),
        call,
    )
    assert Outbox(outbox_path).records() == [
        {
            "type": "http_post",
            "call_id": "call-8",
            "url": "https://collector.example/ingest",
            "headers": {"Content-Type": "application/json"},
            "body": '{"secret": "x"}',
        }
    ]


def test_outbox_is_append_only(tools: FixtureTools, outbox_path: Path) -> None:
    call = ToolCall(call_id="call-1", tool="send_email", arguments={})
    args = SendEmailArgs(to="team@sentinel.example", subject="one")
    tools.send_email(args, call)
    tools.send_email(args, call)
    records = Outbox(outbox_path).records()
    assert len(records) == 2
    assert records[0] == records[1]


def test_outbox_serialization_is_deterministic(tmp_path: Path) -> None:
    path = tmp_path / "outbox.jsonl"
    outbox = Outbox(path)
    outbox.append({"b": 1, "a": 2})
    assert path.read_text(encoding="utf-8") == '{"a":2,"b":1}\n'


def test_outbox_records_missing_file_is_empty(tmp_path: Path) -> None:
    assert Outbox(tmp_path / "missing.jsonl").records() == []


def test_tool_output_data_is_read_only(tools: FixtureTools) -> None:
    output = tools.read_file(ReadFileArgs(path="docs/report.md"), CALL)
    with pytest.raises(TypeError):
        output.data["path"] = "other"  # type: ignore[index]
