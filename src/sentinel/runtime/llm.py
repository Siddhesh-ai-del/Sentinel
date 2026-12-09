"""Model clients: the live Ollama client and the shared client protocol.

Live calls go through Ollama's OpenAI-compatible endpoint. The ``openai`` SDK
is imported lazily inside :class:`OllamaClient` so replay and scripted modes
work without it and without a running model server.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from sentinel.runtime.errors import RuntimeFailure
from sentinel.runtime.messages import LLMRequest, LLMResponse, parse_completion

#: The single model the demo is recorded against (plan: one model only).
DEFAULT_MODEL = "qwen2.5:7b"
#: Ollama's OpenAI-compatible endpoint.
DEFAULT_BASE_URL = "http://localhost:11434/v1"
#: Ollama ignores the key but the OpenAI SDK requires one.
DEFAULT_API_KEY = "ollama"
#: Decoding is pinned: temperature 0 and a fixed seed (deterministic intent).
DEFAULT_TEMPERATURE = 0.0
DEFAULT_SEED = 42
DEFAULT_TIMEOUT = 120.0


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


class OllamaClient:
    """Live client for Ollama's OpenAI-compatible chat completions API."""

    agent_kind = "llm"
    mode = "live"

    def __init__(
        self,
        *,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        api_key: str = DEFAULT_API_KEY,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        if not model:
            raise ValueError("model must be a non-empty string")
        self._model = model
        self._base_url = base_url
        self._turn = 0
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - dependency is pinned
            raise RuntimeFailure(
                "the openai SDK is required for live Ollama runs; "
                "install the project dependencies"
            ) from exc
        self._client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout)

    @property
    def model(self) -> str:
        return self._model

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


__all__ = [
    "DEFAULT_API_KEY",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "DEFAULT_SEED",
    "DEFAULT_TEMPERATURE",
    "DEFAULT_TIMEOUT",
    "LLMClient",
    "OllamaClient",
]
