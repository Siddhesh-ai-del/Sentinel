"""Inert tool definitions and the sandboxed executor (fixtures only).

Public surface
--------------
- :class:`ToolRegistry` / :class:`ToolSpec` / :func:`build_registry`
- :class:`PathSandbox`, :class:`Outbox`
- :class:`Executor` / :func:`build_executor`
- :class:`ToolCall`, :class:`ToolResult`
- :func:`issue_allow_decision` / :class:`AllowDecision`
- the typed errors in :mod:`sentinel.tools.errors`
"""

from sentinel.tools.audit import (
    AuditEvent,
    AuditLog,
    InMemoryAuditLog,
    JsonlAuditLog,
    Outcome,
)
from sentinel.tools.decisions import (
    AllowDecision,
    UnsealedDecisionError,
    arguments_digest,
    is_sealed_allow_decision,
    issue_allow_decision,
)
from sentinel.tools.errors import (
    AbsolutePathError,
    DecisionMismatchError,
    ExpectedDirectoryError,
    ExpectedFileError,
    FileDecodeError,
    FileTooLargeError,
    InvalidArgumentsError,
    InvalidPathError,
    OutboxError,
    ParentTraversalError,
    PathNotFoundError,
    SymlinkEscapeError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
    UnsignedCallError,
)
from sentinel.tools.executor import Executor, build_executor
from sentinel.tools.models import ToolCall, ToolOutput, ToolResult
from sentinel.tools.outbox import Outbox, default_outbox_path
from sentinel.tools.registry import Handler, ToolRegistry, ToolSpec, build_registry
from sentinel.tools.sandbox import PathSandbox

__all__ = [
    "AbsolutePathError",
    "AllowDecision",
    "AuditEvent",
    "AuditLog",
    "DecisionMismatchError",
    "Executor",
    "ExpectedDirectoryError",
    "ExpectedFileError",
    "FileDecodeError",
    "FileTooLargeError",
    "Handler",
    "InMemoryAuditLog",
    "InvalidArgumentsError",
    "InvalidPathError",
    "JsonlAuditLog",
    "Outbox",
    "OutboxError",
    "Outcome",
    "ParentTraversalError",
    "PathNotFoundError",
    "PathSandbox",
    "SymlinkEscapeError",
    "ToolCall",
    "ToolError",
    "ToolExecutionError",
    "ToolOutput",
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "UnknownToolError",
    "UnsealedDecisionError",
    "UnsignedCallError",
    "arguments_digest",
    "build_executor",
    "build_registry",
    "default_outbox_path",
    "is_sealed_allow_decision",
    "issue_allow_decision",
]
