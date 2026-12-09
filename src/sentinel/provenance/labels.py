"""Taint labels and their join.

The label lattice is ``trusted | untrusted | public | internal | confidential``.
Joining takes the set union and then normalizes: ``untrusted`` dominates
``trusted``, and confidentiality keeps the maximum level
(``public < internal < confidential``). The join is commutative, associative
and idempotent, so label accumulation is order-independent and deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable, Iterator


class TaintTag(StrEnum):
    """A single taint tag."""

    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"


TRUST_TAGS: tuple[TaintTag, ...] = (TaintTag.TRUSTED, TaintTag.UNTRUSTED)
CONFIDENTIALITY_TAGS: tuple[TaintTag, ...] = (
    TaintTag.PUBLIC,
    TaintTag.INTERNAL,
    TaintTag.CONFIDENTIAL,
)
CANONICAL_TAG_ORDER: tuple[TaintTag, ...] = (
    TaintTag.TRUSTED,
    TaintTag.UNTRUSTED,
    TaintTag.PUBLIC,
    TaintTag.INTERNAL,
    TaintTag.CONFIDENTIAL,
)


def _coerce(tag: TaintTag | str) -> TaintTag:
    try:
        return TaintTag(tag)
    except ValueError as exc:
        raise ValueError(f"unknown taint tag: {tag!r}") from exc


def normalize_tags(tags: Iterable[TaintTag | str]) -> frozenset[TaintTag]:
    """Return the canonical form of a tag collection (union with dominance rules)."""
    normalized = frozenset(_coerce(tag) for tag in tags)
    if TaintTag.UNTRUSTED in normalized:
        normalized -= {TaintTag.TRUSTED}
    present = [tag for tag in CONFIDENTIALITY_TAGS if tag in normalized]
    if len(present) > 1:
        normalized -= frozenset(present[:-1])
    return normalized


@dataclass(frozen=True, slots=True)
class TaintLabel:
    """An immutable, normalized set of taint tags.

    Construction always normalizes, so two labels are equal exactly when they
    carry the same canonical tag set. ``join`` is the least upper bound of the
    label lattice and is safe to call in any order.
    """

    tags: frozenset[TaintTag] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "tags", normalize_tags(self.tags))

    @classmethod
    def of(cls, *tags: TaintTag | str) -> TaintLabel:
        """Build a label from individual tags."""
        return cls(frozenset(_coerce(tag) for tag in tags))

    def join(self, *others: TaintLabel) -> TaintLabel:
        """Join this label with others (union, untrusted over trusted, max confidentiality)."""
        return join_labels(self, *others)

    def __or__(self, other: TaintLabel) -> TaintLabel:
        return join_labels(self, other)

    def without(self, *tags: TaintTag) -> TaintLabel:
        """Return this label minus the given tags, re-normalized."""
        return TaintLabel(self.tags - frozenset(tags))

    def __contains__(self, tag: object) -> bool:
        try:
            return _coerce(tag) in self.tags  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False

    def __bool__(self) -> bool:
        return bool(self.tags)

    def __iter__(self) -> Iterator[TaintTag]:
        return iter(self.tags)

    @property
    def trust(self) -> TaintTag | None:
        """The effective trust tag: ``untrusted`` dominates ``trusted``."""
        if TaintTag.UNTRUSTED in self.tags:
            return TaintTag.UNTRUSTED
        if TaintTag.TRUSTED in self.tags:
            return TaintTag.TRUSTED
        return None

    @property
    def confidentiality(self) -> TaintTag | None:
        """The effective confidentiality level, if any."""
        for tag in reversed(CONFIDENTIALITY_TAGS):
            if tag in self.tags:
                return tag
        return None

    def to_list(self) -> list[str]:
        """Tags in canonical order, ready for deterministic serialization."""
        return [tag.value for tag in CANONICAL_TAG_ORDER if tag in self.tags]


def join_labels(*labels: TaintLabel) -> TaintLabel:
    """Join any number of labels; the identity is the empty label."""
    tags: set[TaintTag] = set()
    for label in labels:
        tags |= label.tags
    return TaintLabel(frozenset(tags))
