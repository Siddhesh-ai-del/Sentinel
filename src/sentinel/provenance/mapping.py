"""Tiered span mapping from tool-call argument text back to registered sources.

Each source is matched independently, longest text first, at the most precise
tier that can explain it:

1. ``exact``      - the source text occurs verbatim;
2. ``normalized`` - it occurs after NFC, casefold and whitespace collapse;
3. ``token``      - its word sequence occurs as an order-preserving subsequence;
4. ``semantic``   - an optional P2 hook may *add* spans (never remove labels);
5. ``inherited``  - argument text no tier explained inherits the join of the
   context labels, never ``trusted`` (ADR-006).

Spans may overlap (a credential inside a longer email match keeps both
attributions), and all output is sorted deterministically: no randomness, no
set iteration order.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable, Protocol, Sequence

from sentinel.provenance.labels import TaintLabel, TaintTag, join_labels
from sentinel.provenance.normalize import (
    NormalizedView,
    normalize_text,
    normalized_view,
)
from sentinel.provenance.registry import Source, SourceRegistry

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


class MatchTier(StrEnum):
    """How a span was attributed, from strongest to weakest."""

    EXACT = "exact"
    NORMALIZED = "normalized"
    TOKEN = "token"
    SEMANTIC = "semantic"
    INHERITED = "inherited"


_TIER_RANK: dict[MatchTier, int] = {
    MatchTier.EXACT: 0,
    MatchTier.NORMALIZED: 1,
    MatchTier.TOKEN: 2,
    MatchTier.SEMANTIC: 3,
    MatchTier.INHERITED: 4,
}


@dataclass(frozen=True, slots=True)
class SpanMatch:
    """An argument span attributed to a source, or to inheritance when ``source_id`` is None."""

    source_id: str | None
    tier: MatchTier
    start: int
    end: int
    labels: TaintLabel

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError(f"invalid span offsets [{self.start}, {self.end})")
        if not isinstance(self.tier, MatchTier):
            object.__setattr__(self, "tier", MatchTier(self.tier))
        if not isinstance(self.labels, TaintLabel):
            object.__setattr__(self, "labels", TaintLabel(self.labels))

    def to_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "tier": self.tier.value,
            "start": self.start,
            "end": self.end,
            "labels": self.labels.to_list(),
        }


@dataclass(frozen=True, slots=True)
class ArgumentProvenance:
    """The provenance of one tool-call argument string."""

    text: str
    spans: tuple[SpanMatch, ...]
    labels: TaintLabel

    def __post_init__(self) -> None:
        object.__setattr__(self, "spans", tuple(self.spans))
        if not isinstance(self.labels, TaintLabel):
            object.__setattr__(self, "labels", TaintLabel(self.labels))

    @property
    def match(self) -> MatchTier:
        """The weakest tier that contributed; ``inherited`` means some text was unexplained."""
        if not self.spans:
            return MatchTier.INHERITED
        return max((span.tier for span in self.spans), key=_TIER_RANK.__getitem__)

    @property
    def matched_source_ids(self) -> tuple[str, ...]:
        """Sorted ids of sources with at least one concrete span."""
        return tuple(
            sorted(
                {span.source_id for span in self.spans if span.source_id is not None}
            )
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "text": self.text,
            "labels": self.labels.to_list(),
            "match": self.match.value,
            "matched_sources": list(self.matched_source_ids),
            "spans": [span.to_dict() for span in self.spans],
        }


class SemanticMatcher(Protocol):
    """Optional P2 hook.

    Implementations may only *add* ``semantic`` spans: the engine unions their
    labels with the deterministic tiers and never lets them clear a label.
    """

    def match(self, text: str, sources: Sequence[Source]) -> Iterable[SpanMatch]: ...


def map_argument(
    text: str,
    sources: Iterable[Source] = (),
    *,
    semantic_matcher: SemanticMatcher | None = None,
) -> ArgumentProvenance:
    """Map ``text`` back to ``sources`` across the matching tiers."""
    if not isinstance(text, str):
        raise TypeError(f"argument text must be str, got {type(text).__name__}")
    source_tuple = tuple(sources)
    if not text:
        return ArgumentProvenance(text, (), _inherited_labels(source_tuple))

    ordered = sorted(
        source_tuple, key=lambda source: (-len(source.text), source.source_id)
    )
    view = normalized_view(text)
    tokens = _tokenize(text)

    spans: list[SpanMatch] = []
    covered = [False] * len(text)
    for source in ordered:
        span = _best_match(text, view, tokens, source)
        if span is not None:
            spans.append(span)
            _mark(covered, span.start, span.end)

    if semantic_matcher is not None:
        for span in semantic_matcher.match(text, source_tuple):
            _validate_semantic_span(span, len(text))
            spans.append(span)
            _mark(covered, span.start, span.end)

    inherited = _inherited_labels(source_tuple)
    spans.extend(
        SpanMatch(None, MatchTier.INHERITED, start, end, inherited)
        for start, end in _gaps(covered)
    )
    spans.sort(key=_span_sort_key)
    return ArgumentProvenance(
        text=text,
        spans=tuple(spans),
        labels=join_labels(*(span.labels for span in spans)),
    )


class ProvenanceMapper:
    """Convenience facade over a :class:`SourceRegistry` and an optional semantic hook."""

    def __init__(
        self,
        registry: SourceRegistry,
        *,
        semantic_matcher: SemanticMatcher | None = None,
    ) -> None:
        self._registry = registry
        self._semantic_matcher = semantic_matcher

    @property
    def registry(self) -> SourceRegistry:
        return self._registry

    def map(self, text: str) -> ArgumentProvenance:
        return map_argument(
            text, tuple(self._registry), semantic_matcher=self._semantic_matcher
        )


def _best_match(
    text: str,
    view: NormalizedView,
    tokens: tuple[tuple[str, int, int], ...],
    source: Source,
) -> SpanMatch | None:
    if not source.text:
        return None
    exact = text.find(source.text)
    if exact >= 0:
        return SpanMatch(
            source.source_id,
            MatchTier.EXACT,
            exact,
            exact + len(source.text),
            source.labels,
        )
    needle = normalize_text(source.text)
    if needle:
        index = view.text.find(needle)
        if index >= 0:
            start, end = view.origin_span(index, index + len(needle))
            return SpanMatch(
                source.source_id, MatchTier.NORMALIZED, start, end, source.labels
            )
    source_tokens = _tokenize(source.text)
    if source_tokens:
        found = _find_subsequence(tokens, tuple(token for token, _, _ in source_tokens))
        if found is not None:
            first, last = found[0], found[-1]
            return SpanMatch(
                source.source_id,
                MatchTier.TOKEN,
                tokens[first][1],
                tokens[last][2],
                source.labels,
            )
    return None


def _tokenize(text: str) -> tuple[tuple[str, int, int], ...]:
    return tuple(
        (
            unicodedata.normalize("NFC", match.group()).casefold(),
            match.start(),
            match.end(),
        )
        for match in _TOKEN_RE.finditer(text)
    )


def _find_subsequence(
    haystack: tuple[tuple[str, int, int], ...], needle: tuple[str, ...]
) -> tuple[int, ...] | None:
    if not needle:
        return None
    positions: list[int] = []
    cursor = 0
    for index, (token, _, _) in enumerate(haystack):
        if token == needle[cursor]:
            positions.append(index)
            cursor += 1
            if cursor == len(needle):
                return tuple(positions)
    return None


def _mark(covered: list[bool], start: int, end: int) -> None:
    for index in range(start, end):
        covered[index] = True


def _gaps(covered: list[bool]) -> tuple[tuple[int, int], ...]:
    gaps: list[tuple[int, int]] = []
    start: int | None = None
    for index, is_covered in enumerate(covered):
        if not is_covered and start is None:
            start = index
        elif is_covered and start is not None:
            gaps.append((start, index))
            start = None
    if start is not None:
        gaps.append((start, len(covered)))
    return tuple(gaps)


def _inherited_labels(sources: tuple[Source, ...]) -> TaintLabel:
    """Join of the context labels, minus trust: trust is earned by a match, never inherited."""
    if not sources:
        return TaintLabel()
    return join_labels(*(source.labels for source in sources)).without(TaintTag.TRUSTED)


def _validate_semantic_span(span: SpanMatch, text_length: int) -> None:
    if span.tier is not MatchTier.SEMANTIC:
        raise ValueError(
            f"semantic matcher returned tier {span.tier.value!r}; "
            f"only {MatchTier.SEMANTIC.value!r} spans may be added"
        )
    if span.start < 0 or span.end > text_length:
        raise ValueError(
            f"semantic span [{span.start}, {span.end}) is outside [0, {text_length})"
        )


def _span_sort_key(span: SpanMatch) -> tuple[int, int, int, str]:
    return (span.start, span.end, _TIER_RANK[span.tier], span.source_id or "")
