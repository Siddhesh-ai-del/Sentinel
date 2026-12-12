"""Agent runtime: the model loop, the dispatcher pipeline and replay.

Public surface
--------------
- :class:`AgentRuntime` / :class:`RunResult` / :data:`MAX_TURNS`
- :class:`Dispatcher` / :class:`DispatchRecord` / :class:`DispatchOutcome`
- :class:`Cassette` / :class:`ReplayClient` / :class:`RecordingClient`
- :class:`ScriptedClient` / :class:`ScriptedTurn` / :class:`ScriptedCall`
- :class:`LlamaCppClient` (alias ``OllamaClient``) / :class:`LLMClient`
- :class:`Scenario` / :data:`SCENARIOS`
- :func:`build_dispatcher` / :func:`run_scenario` / :class:`RunMode`
"""

from sentinel.runtime.agent import (
    MAX_TURNS,
    STATUS_COMPLETED,
    STATUS_TURN_BUDGET_EXCEEDED,
    AgentRuntime,
    RunResult,
)
from sentinel.runtime.cassette import (
    AGENT_KINDS,
    CASSETTE_SCHEMA_VERSION,
    Cassette,
    CassetteEntry,
    CassetteKey,
    RecordingClient,
    ReplayClient,
    prompt_hash,
)
from sentinel.runtime.dispatcher import (
    DESTINATION_FIELDS,
    DispatchOutcome,
    DispatchRecord,
    Dispatcher,
    ManifestLabeler,
    ResultLabeler,
    destination_for,
)
from sentinel.runtime.errors import (
    CassetteFormatError,
    CassetteMissError,
    RuntimeFailure,
    ScriptExhaustedError,
    ToolCallParseError,
)
from sentinel.runtime.llm import (
    DEFAULT_API_KEY,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_SEED,
    DEFAULT_TEMPERATURE,
    LLMClient,
    LlamaCppClient,
    OllamaClient,
)
from sentinel.runtime.messages import (
    ChatMessage,
    LLMRequest,
    LLMResponse,
    canonical_json,
    parse_completion,
    parse_tool_call,
)
from sentinel.runtime.prompt import SYSTEM_PROMPT, assemble_messages
from sentinel.runtime.scenarios import SCENARIOS, Scenario, get_scenario
from sentinel.runtime.scripted import ScriptedCall, ScriptedClient, ScriptedTurn
from sentinel.runtime.session import (
    PERMISSIVE_POLICY,
    RunMode,
    build_dispatcher,
    run_scenario,
)
from sentinel.runtime.trace import (
    AGENT_KINDS as TRACE_AGENT_KINDS,
    CLIENT_MODES,
    TRACE_SCHEMA_VERSION,
    RunTrace,
    TurnRecord,
)

__all__ = [
    "AGENT_KINDS",
    "CASSETTE_SCHEMA_VERSION",
    "CLIENT_MODES",
    "DEFAULT_API_KEY",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "DEFAULT_SEED",
    "DEFAULT_TEMPERATURE",
    "DESTINATION_FIELDS",
    "MAX_TURNS",
    "PERMISSIVE_POLICY",
    "SCENARIOS",
    "STATUS_COMPLETED",
    "STATUS_TURN_BUDGET_EXCEEDED",
    "SYSTEM_PROMPT",
    "TRACE_AGENT_KINDS",
    "TRACE_SCHEMA_VERSION",
    "AgentRuntime",
    "Cassette",
    "CassetteEntry",
    "CassetteFormatError",
    "CassetteKey",
    "CassetteMissError",
    "ChatMessage",
    "DispatchOutcome",
    "DispatchRecord",
    "Dispatcher",
    "LLMClient",
    "LLMRequest",
    "LLMResponse",
    "LlamaCppClient",
    "ManifestLabeler",
    "OllamaClient",
    "RecordingClient",
    "ReplayClient",
    "ResultLabeler",
    "RunMode",
    "RunResult",
    "RunTrace",
    "RuntimeFailure",
    "Scenario",
    "ScriptExhaustedError",
    "ScriptedCall",
    "ScriptedClient",
    "ScriptedTurn",
    "ToolCallParseError",
    "TurnRecord",
    "assemble_messages",
    "build_dispatcher",
    "canonical_json",
    "destination_for",
    "get_scenario",
    "parse_completion",
    "parse_tool_call",
    "prompt_hash",
    "run_scenario",
]
