"""In-memory source registry.

Every datum that can influence a tool call (a user request, a tool result, a
file read, a web page) is registered as a :class:`Source` carrying its text,
its taint labels and, when it came from disk, the fixture path it was loaded
from. Iteration follows registration order, which keeps output deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Iterator

from sentinel.provenance.labels import TaintLabel, TaintTag, join_labels


class DuplicateSourceError(ValueError):
    """Raised when a source id is registered twice; taint must never be silently replaced."""


@dataclass(frozen=True, slots=True)
class Source:
    """A registered origin of data.

    Attributes
    ----------
    source_id:
        Stable identifier used by spans, traces and policy reasons.
    labels:
        Taint of the content (normalized on construction).
    text:
        The exact content that was ingested; span mapping searches it.
    fixture_path:
        Optional path of the fixture the text was loaded from, for replay.
    """

    source_id: str
    labels: TaintLabel
    text: str
    fixture_path: str | None = None

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("source_id must be a non-empty string")
        if not isinstance(self.labels, TaintLabel):
            object.__setattr__(self, "labels", TaintLabel(self.labels))


class SourceRegistry:
    """An insertion-ordered collection of sources, addressable by id."""

    def __init__(self, sources: Iterable[Source] = ()) -> None:
        self._sources: dict[str, Source] = {}
        for source in sources:
            self.register(source)

    def register(self, source: Source) -> Source:
        """Register ``source`` and return it; reject duplicate ids."""
        if source.source_id in self._sources:
            raise DuplicateSourceError(
                f"source {source.source_id!r} is already registered"
            )
        self._sources[source.source_id] = source
        return source

    def add(
        self,
        source_id: str,
        labels: TaintLabel | Iterable[TaintTag | str],
        text: str,
        fixture_path: str | None = None,
    ) -> Source:
        """Build and register a source in one step."""
        label = labels if isinstance(labels, TaintLabel) else TaintLabel(labels)
        return self.register(Source(source_id, label, text, fixture_path))

    def get(self, source_id: str) -> Source:
        try:
            return self._sources[source_id]
        except KeyError as exc:
            raise KeyError(f"source {source_id!r} is not registered") from exc

    def labels(self) -> TaintLabel:
        """The join of every registered source label."""
        return join_labels(*(source.labels for source in self._sources.values()))

    @property
    def source_ids(self) -> tuple[str, ...]:
        return tuple(self._sources)

    def __iter__(self) -> Iterator[Source]:
        return iter(self._sources.values())

    def __len__(self) -> int:
        return len(self._sources)

    def __contains__(self, source_id: object) -> bool:
        return source_id in self._sources
