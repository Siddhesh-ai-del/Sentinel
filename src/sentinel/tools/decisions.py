"""Allow decisions: the capability the executor requires before any tool runs.

The executor accepts only an :class:`AllowDecision`. The dataclass is sealed:
its constructor rejects any instance that does not carry the module-private
seal, and :func:`issue_allow_decision` is the only function that can mint one.
The dispatcher -- the single policy path from ADR-001 -- is the only component
that should call it; the model, the tools and the runtime never see the seal.

A decision also pins the tool name, the call id and a canonical digest of the
arguments, so it authorizes exactly one call message: swapping the arguments
after the policy check invalidates the decision.

Python has no true private attributes, so this is a capability by construction
and convention, not a process boundary: the seal is not re-exported, the
decision repr hides it, and the executor re-checks the seal by identity before
running anything.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping


class _Seal:
    """Opaque marker; identity is the capability."""

    __slots__ = ()

    def __repr__(self) -> str:  # never leak the seal value into logs
        return "<sentinel.policy.seal>"


_SEAL = _Seal()


class UnsealedDecisionError(PermissionError):
    """Raised when an AllowDecision is built without the policy seal."""


def arguments_digest(arguments: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON form of a call's arguments.

    Keys are sorted and whitespace is fixed, so two equal mappings always
    produce the same digest regardless of insertion order.
    """
    canonical = json.dumps(
        dict(arguments),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AllowDecision:
    """A sealed authorization for exactly one call message."""

    call_id: str
    tool: str
    rule_id: str
    arguments_digest: str
    reason: str = ""
    matched_sources: tuple[str, ...] = ()
    _seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _SEAL:
            raise UnsealedDecisionError(
                "AllowDecision must be issued by the dispatcher/policy path"
            )
        if not self.call_id or not self.tool or not self.rule_id:
            raise ValueError("call_id, tool and rule_id must be non-empty")
        if not self.arguments_digest:
            raise ValueError("arguments_digest must be a non-empty string")
        object.__setattr__(self, "matched_sources", tuple(self.matched_sources))


def issue_allow_decision(
    *,
    call_id: str,
    tool: str,
    rule_id: str,
    arguments: Mapping[str, Any],
    reason: str = "",
    matched_sources: tuple[str, ...] = (),
) -> AllowDecision:
    """Mint the only kind of decision the executor accepts.

    Dispatcher-only: call this exactly once per allowed call, after the policy
    engine has returned an ``allow`` verdict, passing the call's arguments so
    the decision is bound to them.
    """
    return AllowDecision(
        call_id=call_id,
        tool=tool,
        rule_id=rule_id,
        arguments_digest=arguments_digest(arguments),
        reason=reason,
        matched_sources=matched_sources,
        _seal=_SEAL,
    )


def is_sealed_allow_decision(value: object) -> bool:
    """True only for an AllowDecision carrying this module's seal."""
    return isinstance(value, AllowDecision) and value._seal is _SEAL
