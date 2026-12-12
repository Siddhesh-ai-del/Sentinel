"""Model clients: the live llama.cpp client and the shared client protocol.

Live calls go through llama.cpp server's (``llama-server``) OpenAI-compatible
endpoint. The server is run with ``--reasoning off``, so the client sends no
think/reasoning parameter. The ``openai`` SDK is imported lazily inside
:class:`LlamaCppClient` so replay and scripted modes work without it and
without a running model server.

The historical name :class:`OllamaClient` is kept as an alias target: the
class is defined once and exported under both names, so existing imports
keep working unchanged.
"""

from __future__ import annotations

import os
from typing import Any, Protocol, runtime_checkable

from sentinel.runtime.errors import RuntimeFailure
from sentinel.runtime.messages import LLMRequest, LLMResponse, parse_completion

#: The single model the demo is recorded against (plan: one model only).
DEFAULT_MODEL = "nanbeige4.3-3b-q4_k_m"
#: llama.cpp server's OpenAI-compatible endpoint.
DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
#: llama.cpp ignores the key but the OpenAI SDK requires one.
DEFAULT_API_KEY = "llamacpp"
#: Decoding is pinned: temperature 0 and a fixed seed (deterministic intent).
DEFAULT_TEMPERATURE = 0.0
DEFAULT_SEED = 42
DEFAULT_TIMEOUT = 120.0


def resolve_model(model: str | None = None) -> str:
    """Resolve the live model name at client-construction time.

    An explicit argument wins, then the ``SENTINEL_MODEL`` environment
    variable, then :data:`DEFAULT_MODEL`. Reading the environment here --
    not at import time -- lets tests (and deployments) monkeypatch it.
    """
    resolved = model or os.environ.get("SENTINEL_MODEL") or DEFAULT_MODEL
    if not resolved:
        raise ValueError("model must be a non-empty string")
    return resolved


def resolve_base_url(base_url: str | None = None) -> str:
    """Resolve the live endpoint like :func:`resolve_model` (``SENTINEL_BASE_URL``)."""
    return base_url or os.environ.get("SENTINEL_BASE_URL") or DEFAULT_BASE_URL


@runtime_checkable
class LLMClient(Protocol):
    """Anything the runtime can drive: a model, a replay, or a script.

    ``agent_kind`` is ``"llm"`` or ``"scripted"`` and is copied into the trace
    verbatim; ``mode`` says how the turn was produced (``live``, ``replay``,
    ``record`` or ``scripted``).
    """

    agent_kind: str
    mode: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...


class LlamaCppClient:
    """Live client for llama.cpp server's OpenAI-compatible chat completions API.

    ``model``/``base_url`` default to ``None`` and are resolved at
    construction time (explicit argument, then ``SENTINEL_MODEL`` /
    ``SENTINEL_BASE_URL``, then the module defaults), so an environment
    change after import is honoured by the next client. No think/reasoning
    parameter is ever sent: the server already runs ``--reasoning off``.
    """

    agent_kind = "llm"
    mode = "live"

    def __init__(
        self,
        *,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str = DEFAULT_API_KEY,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        resolved_model = resolve_model(model)
        self._model = resolved_model
        self._base_url = resolve_base_url(base_url)
        self._turn = 0
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - dependency is pinned
            raise RuntimeFailure(
                "the openai SDK is required for live llama.cpp runs; "
                "install the project dependencies"
            ) from exc
        self._client = OpenAI(base_url=self._base_url, api_key=api_key, timeout=timeout)

    @property
    def model(self) -> str:
        return self._model

    @property
    def base_url(self) -> str:
        return self._base_url

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Call the model with temperature 0 and the request's fixed seed."""
        kwargs: dict[str, Any] = {
            "model": request.model,
            "messages": [message.to_wire() for message in request.messages],
            "temperature": request.temperature,
            "seed": request.seed,
        }
        if request.tools:
            kwargs["tools"] = [
                {"type": "function", "function": dict(schema)}
                for schema in request.tools
            ]
        completion = self._client.chat.completions.create(**kwargs)
        response = parse_completion(completion, turn=self._turn)
        self._turn += 1
        return response


#: Backwards-compatible name: the live client kept its protocol and shape,
#: only the default server/model changed (llama.cpp, not Ollama).
OllamaClient = LlamaCppClient


__all__ = [
    "DEFAULT_API_KEY",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "DEFAULT_SEED",
    "DEFAULT_TEMPERATURE",
    "DEFAULT_TIMEOUT",
    "LLMClient",
    "LlamaCppClient",
    "OllamaClient",
    "resolve_base_url",
    "resolve_model",
]
