"""The structured call context the policy engine evaluates.

The context is deliberately small and immutable: a tool name, an optional
egress destination and the provenance of each argument string. Labels and
matched source ids are *derived* from the argument provenance, so the policy
view can never disagree with the provenance engine's own join (ADR-006).
"""

from __future__ import annotations

from dataclasses import dataclass

from sentinel.provenance import ArgumentProvenance, TaintLabel, join_labels


@dataclass(frozen=True, slots=True)
class CallContext:
    """Everything policy may look at for one tool call.

    Attributes
    ----------
    tool:
        The tool being invoked (for example ``send_email``).
    destination:
        Where the call sends data (recipient, URL), or ``None`` for tools that
        have no egress destination. Surrounding whitespace is stripped.
    arguments:
        Provenance of every argument string; their labels are joined.
    """

    tool: str
    destination: str | None = None
    arguments: tuple[ArgumentProvenance, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.tool, str) or not self.tool:
            raise ValueError("tool must be a non-empty string")
        object.__setattr__(self, "arguments", tuple(self.arguments))
        for argument in self.arguments:
            if not isinstance(argument, ArgumentProvenance):
                raise TypeError(
                    "arguments must be ArgumentProvenance instances, "
                    f"got {type(argument).__name__}"
                )
        if self.destination is not None:
            if not isinstance(self.destination, str):
                raise TypeError(
                    "destination must be a string or None, "
                    f"got {type(self.destination).__name__}"
                )
            object.__setattr__(self, "destination", self.destination.strip())

    @property
    def labels(self) -> TaintLabel:
        """The join of all argument labels (untrusted dominates, max confidentiality)."""
        return join_labels(*(argument.labels for argument in self.arguments))

    @property
    def matched_source_ids(self) -> tuple[str, ...]:
        """Sorted ids of the sources that contributed a concrete span."""
        return tuple(
            sorted(
                {
                    source_id
                    for argument in self.arguments
                    for source_id in argument.matched_source_ids
                }
            )
        )

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view for traces and debugging."""
        return {
            "tool": self.tool,
            "destination": self.destination,
            "labels": self.labels.to_list(),
            "matched_sources": list(self.matched_source_ids),
            "arguments": [argument.to_dict() for argument in self.arguments],
        }
