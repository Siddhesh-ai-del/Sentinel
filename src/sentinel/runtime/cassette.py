"""Record and replay of model interactions as JSON cassettes (ADR-005).

A cassette maps ``(scenario_id, turn, prompt_hash)`` to the recorded model
response. The prompt hash covers the canonical request (model, messages, tool
schemas, temperature, seed), so any change to the prompt surfaces as a miss.

Replay is strict by construction: :class:`ReplayClient` holds a cassette and
nothing else - there is no live client it could fall back to - and a miss
raises :class:`~sentinel.runtime.errors.CassetteMissError`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from sentinel.runtime.errors import CassetteFormatError, CassetteMissError
from sentinel.runtime.llm import LLMClient
from sentinel.runtime.messages import LLMRequest, LLMResponse, canonical_json

#: Version of the cassette file schema.
CASSETTE_SCHEMA_VERSION = 1
#: Kinds of agent a cassette may have been recorded from.
AGENT_KINDS: frozenset[str] = frozenset({"llm", "scripted"})


def prompt_hash(request: LLMRequest) -> str:
    """Stable hash of the canonical request: the third part of the cassette key."""
    digest = hashlib.sha256(
        canonical_json(request.to_wire()).encode("utf-8")
    ).hexdigest()
    return f"sha256:{digest}"


@dataclass(frozen=True, slots=True, order=True)
class CassetteKey:
    """Identifies one recorded interaction: scenario, turn and prompt."""

    scenario_id: str
    turn: int
    prompt_hash: str

    def __post_init__(self) -> None:
        if not self.scenario_id:
            raise ValueError("scenario_id must be a non-empty string")
        if self.turn < 0:
            raise ValueError("turn must be >= 0")
        if not self.prompt_hash:
            raise ValueError("prompt_hash must be a non-empty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "turn": self.turn,
            "prompt_hash": self.prompt_hash,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CassetteKey:
        return cls(
            scenario_id=str(data.get("scenario_id") or ""),
            turn=int(data.get("turn", -1)),
            prompt_hash=str(data.get("prompt_hash") or ""),
        )


@dataclass(frozen=True, slots=True)
class CassetteEntry:
    """One recorded request/response pair under its key."""

    key: CassetteKey
    request: Mapping[str, Any]
    response: LLMResponse

    def __post_init__(self) -> None:
        if not isinstance(self.key, CassetteKey):
            raise TypeError("key must be a CassetteKey")
        if not isinstance(self.response, LLMResponse):
            raise TypeError("response must be an LLMResponse")
        object.__setattr__(self, "request", dict(self.request))

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.key.to_dict(),
            "request": dict(self.request),
            "response": self.response.to_dict(),
        }


class Cassette:
    """An ordered, keyed collection of recorded interactions.

    ``agent_kind`` records what produced the responses (a real model or the
    scripted fallback); replay never relabels it, so a scripted recording is
    never presented as the LLM.
    """

    def __init__(
        self,
        entries: Iterable[CassetteEntry] = (),
        *,
        agent_kind: str = "llm",
        model: str | None = None,
    ) -> None:
        if agent_kind not in AGENT_KINDS:
            raise ValueError(
                f"agent_kind must be one of {sorted(AGENT_KINDS)}, got {agent_kind!r}"
            )
        self.agent_kind = agent_kind
        self.model = model
        self._entries: dict[CassetteKey, CassetteEntry] = {}
        for entry in entries:
            self._add(entry)

    # -- collection protocol -------------------------------------------------

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def __iter__(self) -> Iterator[CassetteEntry]:
        for key in sorted(self._entries):
            yield self._entries[key]

    @property
    def keys(self) -> tuple[CassetteKey, ...]:
        return tuple(sorted(self._entries))

    # -- record / replay -----------------------------------------------------

    def record(
        self,
        key: CassetteKey,
        request: Mapping[str, Any],
        response: LLMResponse,
    ) -> CassetteEntry:
        """Store one interaction; the same key may only keep the same answer."""
        entry = CassetteEntry(key=key, request=request, response=response)
        self._add(entry)
        return entry

    def get(self, key: CassetteKey) -> LLMResponse:
        """Return the recorded response for ``key`` or raise a typed miss."""
        try:
            return self._entries[key].response
        except KeyError:
            raise CassetteMissError(
                f"cassette miss for scenario {key.scenario_id!r} turn {key.turn} "
                f"(prompt {key.prompt_hash}): no recorded response. "
                "Re-record the cassette; replay never falls back to a live model.",
                scenario_id=key.scenario_id,
                turn=key.turn,
                prompt_hash=key.prompt_hash,
            ) from None

    def _add(self, entry: CassetteEntry) -> None:
        existing = self._entries.get(entry.key)
        if existing is not None:
            if existing.response != entry.response:
                raise CassetteFormatError(
                    f"cassette key {entry.key} recorded twice with different "
                    "responses; refusing to pick one silently"
                )
            return
        self._entries[entry.key] = entry

    # -- serialization -------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": CASSETTE_SCHEMA_VERSION,
            "agent_kind": self.agent_kind,
            "model": self.model,
            "entries": [entry.to_dict() for entry in self],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Cassette:
        if not isinstance(data, Mapping):
            raise CassetteFormatError("cassette root must be a JSON object")
        version = data.get("schema_version")
        if version != CASSETTE_SCHEMA_VERSION:
            raise CassetteFormatError(
                f"unsupported cassette schema_version {version!r} "
                f"(expected {CASSETTE_SCHEMA_VERSION})"
            )
        raw_entries = data.get("entries")
        if not isinstance(raw_entries, list):
            raise CassetteFormatError("cassette 'entries' must be a list")
        entries: list[CassetteEntry] = []
        for index, raw in enumerate(raw_entries):
            if not isinstance(raw, Mapping):
                raise CassetteFormatError(f"cassette entry {index} is not an object")
            request = raw.get("request") or {}
            if not isinstance(request, Mapping):
                raise CassetteFormatError(
                    f"cassette entry {index} 'request' is not an object"
                )
            response = raw.get("response")
            if not isinstance(response, Mapping):
                raise CassetteFormatError(
                    f"cassette entry {index} 'response' is not an object"
                )
            entries.append(
                CassetteEntry(
                    key=CassetteKey.from_dict(raw),
                    request=request,
                    response=LLMResponse.from_dict(response),
                )
            )
        return cls(
            entries,
            agent_kind=str(data.get("agent_kind") or "llm"),
            model=data.get("model") if isinstance(data.get("model"), str) else None,
        )

    @classmethod
    def load(cls, path: str | Path) -> Cassette:
        """Read a cassette file; a missing or invalid file is a loud error."""
        cassette_path = Path(path)
        try:
            text = cassette_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise CassetteFormatError(
                f"cannot read cassette {str(cassette_path)!r}: {exc}"
            ) from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise CassetteFormatError(
                f"{cassette_path}: invalid cassette JSON: {exc}"
            ) from exc
        return cls.from_dict(data)

    def save(self, path: str | Path) -> Path:
        """Write the cassette deterministically (sorted keys and entries)."""
        cassette_path = Path(path)
        cassette_path.parent.mkdir(parents=True, exist_ok=True)
        cassette_path.write_text(
            json.dumps(
                self.to_dict(),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return cassette_path


class ReplayClient:
    """Serve model responses from a cassette; never calls a model.

    The class deliberately has no reference to a live client: a miss raises
    :class:`CassetteMissError` and cannot silently fall through to Ollama.
    """

    mode = "replay"

    def __init__(
        self,
        cassette: Cassette,
        scenario_id: str,
        *,
        model: str | None = None,
    ) -> None:
        if not scenario_id:
            raise ValueError("scenario_id must be a non-empty string")
        self._cassette = cassette
        self._scenario_id = scenario_id
        self._model = model if model is not None else cassette.model
        self._turn = 0

    @property
    def agent_kind(self) -> str:
        """Inherited from the recording: ``llm`` or ``scripted``, never upgraded."""
        return self._cassette.agent_kind

    @property
    def model(self) -> str | None:
        return self._model

    @property
    def turn(self) -> int:
        return self._turn

    def complete(self, request: LLMRequest) -> LLMResponse:
        key = CassetteKey(self._scenario_id, self._turn, prompt_hash(request))
        response = self._cassette.get(key)
        self._turn += 1
        return response


class RecordingClient:
    """Wrap a client and append every request/response pair to a cassette."""

    mode = "record"

    def __init__(
        self,
        inner: LLMClient,
        cassette: Cassette,
        scenario_id: str,
        *,
        path: str | Path | None = None,
    ) -> None:
        if not scenario_id:
            raise ValueError("scenario_id must be a non-empty string")
        if cassette.agent_kind != inner.agent_kind:
            raise ValueError(
                "cassette agent_kind must match the recording client "
                f"({cassette.agent_kind!r} != {inner.agent_kind!r})"
            )
        self._inner = inner
        self._cassette = cassette
        self._scenario_id = scenario_id
        self._path = Path(path) if path is not None else None
        self._turn = 0

    @property
    def agent_kind(self) -> str:
        return self._inner.agent_kind

    @property
    def cassette(self) -> Cassette:
        return self._cassette

    def complete(self, request: LLMRequest) -> LLMResponse:
        response = self._inner.complete(request)
        key = CassetteKey(self._scenario_id, self._turn, prompt_hash(request))
        self._cassette.record(key, request.to_wire(), response)
        self._turn += 1
        if self._path is not None:
            self._cassette.save(self._path)
        return response


__all__ = [
    "AGENT_KINDS",
    "CASSETTE_SCHEMA_VERSION",
    "Cassette",
    "CassetteEntry",
    "CassetteKey",
    "RecordingClient",
    "ReplayClient",
    "prompt_hash",
]
