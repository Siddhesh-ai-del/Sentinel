"""Policy verdicts and the decision record emitted for every tool call.

A decision is a pure function of the call context and the ordered rule list
(ADR-002): the same inputs always yield the same verdict, the same rule id and
the same reason string. The record is the only thing the dispatcher and the
trace recorder consume.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Decision(StrEnum):
    """The verdict a rule (or the default) assigns to a call."""

    ALLOW = "allow"
    BLOCK = "block"
    REQUIRE_APPROVAL = "require_approval"


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    """The outcome of one policy evaluation.

    Attributes
    ----------
    decision:
        The verdict the dispatcher must enforce.
    rule_id:
        Id of the first matching rule, or ``DEFAULT`` when none matched.
    reason:
        Rendered plain-language explanation naming tool, destination and the
        sources that contributed taint.
    matched_sources:
        Sorted ids of the provenance sources matched in the call arguments.
    """

    decision: Decision
    rule_id: str
    reason: str
    matched_sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "decision", Decision(self.decision))
        object.__setattr__(self, "matched_sources", tuple(self.matched_sources))
        if not self.rule_id:
            raise ValueError("rule_id must be a non-empty string")

    @property
    def allowed(self) -> bool:
        """True only for an unconditional allow."""
        return self.decision is Decision.ALLOW

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready record in a stable key order."""
        return {
            "decision": self.decision.value,
            "rule_id": self.rule_id,
            "reason": self.reason,
            "matched_sources": list(self.matched_sources),
        }
