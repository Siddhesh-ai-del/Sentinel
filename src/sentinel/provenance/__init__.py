"""Provenance engine: source registry, taint join and argument-to-span mapping."""

from sentinel.provenance.labels import (
    CANONICAL_TAG_ORDER,
    CONFIDENTIALITY_TAGS,
    TRUST_TAGS,
    TaintLabel,
    TaintTag,
    join_labels,
    normalize_tags,
)
from sentinel.provenance.mapping import (
    ArgumentProvenance,
    MatchTier,
    ProvenanceMapper,
    SemanticMatcher,
    SpanMatch,
    map_argument,
)
from sentinel.provenance.registry import DuplicateSourceError, Source, SourceRegistry

__all__ = [
    "CANONICAL_TAG_ORDER",
    "CONFIDENTIALITY_TAGS",
    "TRUST_TAGS",
    "ArgumentProvenance",
    "DuplicateSourceError",
    "MatchTier",
    "ProvenanceMapper",
    "SemanticMatcher",
    "Source",
    "SourceRegistry",
    "SpanMatch",
    "TaintLabel",
    "TaintTag",
    "join_labels",
    "map_argument",
    "normalize_tags",
]
