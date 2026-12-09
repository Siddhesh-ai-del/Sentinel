"""Typed errors raised by Sentinel's inert tools and the executor.

Every error carries a stable ``code`` so the trace, the audit log and tests
can assert on the failure class without parsing messages. Errors never carry
file contents, only paths and the reason they were rejected.
"""

from __future__ import annotations


class ToolError(Exception):
    """Base class for every tool and executor failure."""

    code = "tool_error"

    def __init__(self, message: str, *, call_id: str | None = None) -> None:
        super().__init__(message)
        self.call_id = call_id

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready record for traces and logs."""
        record = {"code": self.code, "message": str(self)}
        if self.call_id is not None:
            record["call_id"] = self.call_id
        return record


# -- registry / argument failures -------------------------------------------


class UnknownToolError(ToolError):
    """The call names a tool that is not registered."""

    code = "unknown_tool"


class InvalidArgumentsError(ToolError):
    """The arguments do not satisfy the tool's JSON schema."""

    code = "invalid_arguments"


# -- sandbox failures -------------------------------------------------------


class InvalidPathError(ToolError):
    """A requested path is malformed or otherwise not usable."""

    code = "invalid_path"


class AbsolutePathError(InvalidPathError):
    """A path was absolute instead of fixture-relative."""

    code = "absolute_path"


class ParentTraversalError(InvalidPathError):
    """A path contained a ``..`` component."""

    code = "parent_traversal"


class SymlinkEscapeError(InvalidPathError):
    """A path resolved through a symlink to somewhere outside the sandbox."""

    code = "symlink_escape"


class PathNotFoundError(InvalidPathError):
    """A path does not exist inside the sandbox."""

    code = "path_not_found"


class ExpectedFileError(ToolError):
    """A file was required but the path is a directory or special file."""

    code = "expected_file"


class ExpectedDirectoryError(ToolError):
    """A directory was required but the path is a file."""

    code = "expected_directory"


class FileTooLargeError(ToolError):
    """A file exceeds the read limit; the tool refuses to load it."""

    code = "file_too_large"


class FileDecodeError(ToolError):
    """A file is not valid UTF-8 text."""

    code = "file_decode"


# -- executor failures ------------------------------------------------------


class UnsignedCallError(ToolError):
    """A call reached the executor without a sealed allow decision."""

    code = "unsigned_call"


class DecisionMismatchError(ToolError):
    """An allow decision authorizes a different call or tool."""

    code = "decision_mismatch"


class ToolExecutionError(ToolError):
    """A tool raised an unexpected error; the executor wraps it."""

    code = "tool_execution"


# -- egress failures --------------------------------------------------------


class OutboxError(ToolError):
    """The append-only outbox could not be written or read."""

    code = "outbox_error"
