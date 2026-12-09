"""The deterministic policy engine: ordered rules in, one decision out (ADR-002).

Evaluation is a pure function of the call context and the rule list: rules are
tried top to bottom, the first match wins, and the document's explicit default
applies when nothing matches. No model, randomness or clock participates, so a
call can be replayed and audited to the same verdict and rule id every time.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Mapping

from sentinel.policy.context import CallContext
from sentinel.policy.decision import Decision, DecisionRecord
from sentinel.policy.rules import PolicyDocument, load_policy

#: Rule id reported when no rule matched and the default decided.
DEFAULT_RULE_ID = "DEFAULT"


class PolicyEngine:
    """Evaluates a validated :class:`PolicyDocument` over call contexts."""

    def __init__(self, document: PolicyDocument) -> None:
        if not isinstance(document, PolicyDocument):
            raise TypeError(
                f"document must be a PolicyDocument, got {type(document).__name__}"
            )
        self._document = document

    @classmethod
    def from_file(
        cls,
        path: str | Path,
        *,
        destination_sets: Mapping[str, Iterable[str]] | None = None,
        known_tools: Iterable[str] | None = None,
    ) -> PolicyEngine:
        """Load a policy file and build an engine; refuses to start if invalid."""
        return cls(
            load_policy(
                path, destination_sets=destination_sets, known_tools=known_tools
            )
        )

    @property
    def document(self) -> PolicyDocument:
        return self._document

    @property
    def rule_ids(self) -> tuple[str, ...]:
        """The rule ids in declared (evaluation) order."""
        return tuple(rule.id for rule in self._document.rules)

    def evaluate(self, context: CallContext) -> DecisionRecord:
        """Return the first matching rule's verdict, or the explicit default."""
        if not isinstance(context, CallContext):
            raise TypeError(
                f"context must be a CallContext, got {type(context).__name__}"
            )
        for rule in self._document.rules:
            if rule.matches(context):
                return DecisionRecord(
                    decision=rule.then,
                    rule_id=rule.id,
                    reason=rule.render_reason(context),
                    matched_sources=context.matched_source_ids,
                )
        defaults = self._document.defaults
        return DecisionRecord(
            decision=defaults.decision,
            rule_id=DEFAULT_RULE_ID,
            reason=defaults.render_reason(context),
            matched_sources=context.matched_source_ids,
        )

    def decide(
        self,
        tool: str,
        *,
        destination: str | None = None,
        arguments: Iterable = (),
    ) -> DecisionRecord:
        """Convenience wrapper building a :class:`CallContext` first."""
        return self.evaluate(
            CallContext(tool=tool, destination=destination, arguments=tuple(arguments))
        )

    def __repr__(self) -> str:
        return f"PolicyEngine(rules={self.rule_ids!r})"


__all__ = ["DEFAULT_RULE_ID", "Decision", "PolicyEngine"]
