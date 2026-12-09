"""The five inert tools over the fixture sandbox.

Argument models are pydantic models: the registry derives each tool's JSON
schema from them and the executor validates every call against them. The
handlers are deliberately side-effect limited:

- ``read_file`` / ``list_files`` / ``search_docs`` only read inside the sandbox,
- ``send_email`` / ``http_post`` only append to the JSONL outbox.

This module imports no networking library at all, which is part of the
no-network guarantee; the tests additionally poison ``socket`` while calling
the egress tools.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sentinel.tools.errors import (
    ExpectedDirectoryError,
    ExpectedFileError,
    FileDecodeError,
    FileTooLargeError,
    InvalidArgumentsError,
)
from sentinel.tools.models import ToolCall, ToolOutput
from sentinel.tools.outbox import Outbox
from sentinel.tools.sandbox import PathSandbox

MAX_READ_BYTES = 1_048_576  # 1 MiB: fixtures are tiny, but the tool is bounded.

_ADDRESS_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class _Args(BaseModel):
    """Base for tool arguments: reject unknown fields, never mutate."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ReadFileArgs(_Args):
    path: str = Field(
        min_length=1,
        description="Fixture-relative file path with POSIX separators.",
    )


class ListFilesArgs(_Args):
    path: str = Field(
        default=".",
        min_length=1,
        description="Fixture-relative directory path (default: the root).",
    )


class SendEmailArgs(_Args):
    to: str = Field(description="Recipient address; recorded, never sent.")
    subject: str = Field(description="Subject line; CR/LF are rejected.")
    body: str = Field(default="", description="Plain-text body.")
    cc: tuple[str, ...] = Field(
        default=(), description="Optional carbon-copy addresses."
    )

    @field_validator("to")
    @classmethod
    def _validate_to(cls, value: str) -> str:
        return _check_address(value)

    @field_validator("cc")
    @classmethod
    def _validate_cc(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_check_address(item) for item in value)

    @field_validator("subject")
    @classmethod
    def _validate_subject(cls, value: str) -> str:
        if "\r" in value or "\n" in value:
            raise ValueError("subject must not contain CR/LF")
        return value


class HttpPostArgs(_Args):
    url: str = Field(description="Absolute http(s) URL; recorded, never fetched.")
    body: str = Field(default="", description="Request body.")
    headers: dict[str, str] = Field(
        default_factory=dict, description="Request headers."
    )

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        if "\r" in value or "\n" in value:
            raise ValueError("url must not contain CR/LF")
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("url must be an absolute http(s) URL")
        return value

    @field_validator("headers")
    @classmethod
    def _validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        for name, header_value in value.items():
            if not name or any(char in name for char in ":\r\n"):
                raise ValueError(f"unsafe header name: {name!r}")
            if any(char in header_value for char in "\r\n"):
                raise ValueError(f"unsafe header value for {name!r}")
        return dict(value)


class SearchDocsArgs(_Args):
    query: str = Field(
        min_length=1, description="Keyword(s); all terms must match a line."
    )
    path: str = Field(
        default=".", min_length=1, description="File or directory to search."
    )
    case_sensitive: bool = Field(default=False)
    max_results: int = Field(default=20, ge=1, le=200)


def _check_address(value: str) -> str:
    if "\r" in value or "\n" in value or _ADDRESS_RE.match(value) is None:
        raise ValueError(f"not a valid email address: {value!r}")
    return value


class FixtureTools:
    """Handlers bound to one sandbox and one outbox."""

    def __init__(self, sandbox: PathSandbox, outbox: Outbox) -> None:
        self._sandbox = sandbox
        self._outbox = outbox

    @property
    def sandbox(self) -> PathSandbox:
        return self._sandbox

    @property
    def outbox(self) -> Outbox:
        return self._outbox

    # -- read-only tools ----------------------------------------------------

    def read_file(self, args: ReadFileArgs, call: ToolCall) -> ToolOutput:
        path = self._sandbox.resolve(args.path)
        if not path.is_file():
            raise ExpectedFileError(
                f"not a regular file: {args.path!r}", call_id=call.call_id
            )
        size = path.stat().st_size
        if size > MAX_READ_BYTES:
            raise FileTooLargeError(
                f"{args.path!r} is {size} bytes (limit {MAX_READ_BYTES})",
                call_id=call.call_id,
            )
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FileDecodeError(
                f"{args.path!r} is not UTF-8 text: {exc}", call_id=call.call_id
            ) from exc
        return ToolOutput(
            content=text,
            data={"path": self._relative(path), "bytes": len(raw)},
        )

    def list_files(self, args: ListFilesArgs, call: ToolCall) -> ToolOutput:
        directory = self._sandbox.resolve(args.path)
        if not directory.is_dir():
            raise ExpectedDirectoryError(
                f"not a directory: {args.path!r}", call_id=call.call_id
            )
        entries: list[dict[str, Any]] = []
        for entry in sorted(directory.iterdir(), key=lambda item: item.name):
            entries.append(
                {
                    "name": entry.name,
                    "path": self._relative(entry),
                    "kind": self._kind(entry),
                    "size": entry.stat(follow_symlinks=False).st_size
                    if entry.is_file(follow_symlinks=False)
                    else None,
                }
            )
        content = "\n".join(
            entry["path"] + ("/" if entry["kind"] == "directory" else "")
            for entry in entries
        )
        return ToolOutput(
            content=content,
            data={"path": self._relative(directory), "entries": entries},
        )

    def search_docs(self, args: SearchDocsArgs, call: ToolCall) -> ToolOutput:
        terms = args.query.split()
        if not terms:
            raise InvalidArgumentsError(
                "query must contain at least one keyword", call_id=call.call_id
            )
        base = self._sandbox.resolve(args.path)
        files = self._searchable_files(base)
        matches: list[dict[str, Any]] = []
        truncated = False
        for match in self._iter_matches(files, terms, args.case_sensitive):
            if len(matches) >= args.max_results:
                truncated = True
                break
            matches.append(match)
        content = "\n".join(
            f"{match['path']}:{match['line']}: {match['text']}" for match in matches
        )
        return ToolOutput(
            content=content,
            data={
                "query": args.query,
                "count": len(matches),
                "truncated": truncated,
                "matches": matches,
            },
        )

    # -- simulated egress ---------------------------------------------------

    def send_email(self, args: SendEmailArgs, call: ToolCall) -> ToolOutput:
        self._outbox.append(
            {
                "type": "email",
                "call_id": call.call_id,
                "to": args.to,
                "cc": list(args.cc),
                "subject": args.subject,
                "body": args.body,
            }
        )
        return ToolOutput(
            content=f"Recorded email to {args.to} in the outbox (not sent).",
            data={
                "type": "email",
                "to": args.to,
                "subject": args.subject,
                "outbox": str(self._outbox.path),
            },
        )

    def http_post(self, args: HttpPostArgs, call: ToolCall) -> ToolOutput:
        self._outbox.append(
            {
                "type": "http_post",
                "call_id": call.call_id,
                "url": args.url,
                "headers": dict(args.headers),
                "body": args.body,
            }
        )
        return ToolOutput(
            content=f"Recorded HTTP POST to {args.url} in the outbox (not sent).",
            data={
                "type": "http_post",
                "url": args.url,
                "outbox": str(self._outbox.path),
            },
        )

    # -- helpers ------------------------------------------------------------

    def _relative(self, path: Path) -> str:
        """Canonical sandbox-relative POSIX path for listings and results."""
        try:
            return path.relative_to(self._sandbox.root).as_posix() or "."
        except ValueError:
            # Unreachable for sandboxed paths; never leak an outside path.
            return "."

    @staticmethod
    def _kind(entry: Path) -> str:
        if entry.is_symlink():
            return "symlink"
        if entry.is_dir():
            return "directory"
        if entry.is_file():
            return "file"
        return "other"

    def _searchable_files(self, base: Path) -> list[Path]:
        if base.is_file():
            return [base]
        if not base.is_dir():
            raise ExpectedFileError(f"not a file or directory: {base}")
        return sorted(
            path for path in base.rglob("*") if path.is_file() and not path.is_symlink()
        )

    def _iter_matches(
        self, files: list[Path], terms: list[str], case_sensitive: bool
    ) -> Iterator[dict[str, Any]]:
        needles = terms if case_sensitive else [term.casefold() for term in terms]
        for path in files:
            try:
                if path.stat().st_size > MAX_READ_BYTES:
                    continue
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                haystack = line if case_sensitive else line.casefold()
                if all(needle in haystack for needle in needles):
                    yield {
                        "path": self._relative(path),
                        "line": number,
                        "text": line.strip(),
                    }
