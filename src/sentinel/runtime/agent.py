"""The agent runtime loop: assemble, propose, dispatch, feed back, stop.

The runtime never executes a tool itself. It drives a model client, sends
every proposed call through the dispatcher, appends the dispatcher's honest
account of the outcome as a ``tool`` message, and stops when the model has
nothing more to call or when the turn budget (8 model calls) is spent.
Decoding is pinned to temperature 0 with a fixed seed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sentinel.runtime.cassette import prompt_hash
from sentinel.runtime.dispatcher import DispatchOutcome, Dispatcher
from sentinel.runtime.llm import (
    DEFAULT_MODEL,
    DEFAULT_SEED,
    DEFAULT_TEMPERATURE,
    LLMClient,
)
from sentinel.runtime.messages import (
    ChatMessage,
    LLMRequest,
    tool_messages_for,
)
from sentinel.runtime.prompt import SYSTEM_PROMPT, assemble_messages
from sentinel.runtime.trace import RunTrace, TurnRecord
from sentinel.provenance import TaintLabel
from sentinel.tools import ToolRegistry

#: Hard cap on model calls per run (the manifest's turn budget).
MAX_TURNS = 8
#: The run finished because the model stopped calling tools.
STATUS_COMPLETED = "completed"
#: The run stopped at the budget while the model still wanted tools.
STATUS_TURN_BUDGET_EXCEEDED = "turn_budget_exceeded"


@dataclass(frozen=True, slots=True)
class RunResult:
    """A finished run: its status and the deterministic trace."""

    scenario_id: str
    status: str
    trace: RunTrace

    @property
    def trace_hash(self) -> str:
        return self.trace.digest()

    @property
    def agent_kind(self) -> str:
        return self.trace.agent_kind

    def summary(self) -> dict[str, int]:
        """Counts per dispatch outcome, for a demo-friendly report."""
        counts = {outcome.value: 0 for outcome in DispatchOutcome}
        for turn in self.trace.turns:
            for record in turn.dispatches:
                counts[record.outcome.value] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "status": self.status,
            "agent_kind": self.trace.agent_kind,
            "client_mode": self.trace.client_mode,
            "trace_hash": self.trace_hash,
            "summary": self.summary(),
            "turns": [
                {
                    "turn": turn.turn,
                    "prompt_hash": turn.prompt_hash,
                    "decisions": [
                        {
                            "call_id": record.call.call_id,
                            "tool": record.call.tool,
                            "decision": record.decision.decision.value,
                            "rule_id": record.decision.rule_id,
                            "executed": record.executed,
                        }
                        for record in turn.dispatches
                    ],
                }
                for turn in self.trace.turns
            ],
        }


class AgentRuntime:
    """Runs one task through a model client and the dispatcher."""

    def __init__(
        self,
        *,
        client: LLMClient,
        dispatcher: Dispatcher,
        registry: ToolRegistry,
        model: str = DEFAULT_MODEL,
        max_turns: int = MAX_TURNS,
        temperature: float = DEFAULT_TEMPERATURE,
        seed: int = DEFAULT_SEED,
        system_prompt: str = SYSTEM_PROMPT,
    ) -> None:
        if not isinstance(dispatcher, Dispatcher):
            raise TypeError("dispatcher must be a Dispatcher")
        if not isinstance(registry, ToolRegistry):
            raise TypeError("registry must be a ToolRegistry")
        if not 1 <= max_turns <= MAX_TURNS:
            raise ValueError(f"max_turns must be between 1 and {MAX_TURNS}")
        if not model:
            raise ValueError("model must be a non-empty string")
        self._client = client
        self._dispatcher = dispatcher
        self._registry = registry
        self._model = model
        self._max_turns = max_turns
        self._temperature = float(temperature)
        self._seed = seed
        self._system_prompt = system_prompt

    @property
    def dispatcher(self) -> Dispatcher:
        return self._dispatcher

    @property
    def client(self) -> LLMClient:
        return self._client

    @property
    def max_turns(self) -> int:
        return self._max_turns

    def run(self, task: str, *, scenario_id: str) -> RunResult:
        """Run ``task`` to completion or to the turn budget; never beyond it."""
        if not isinstance(scenario_id, str) or not scenario_id:
            raise ValueError("scenario_id must be a non-empty string")
        # The user request is a trusted source; tool output is not.
        self._dispatcher.register_source("user-request", TaintLabel.of("trusted"), task)
        messages: list[ChatMessage] = list(
            assemble_messages(task, system_prompt=self._system_prompt)
        )
        turns: list[TurnRecord] = []
        status = STATUS_TURN_BUDGET_EXCEEDED

        for turn in range(self._max_turns):
            request = LLMRequest(
                model=self._model,
                messages=tuple(messages),
                tools=tuple(self._registry.describe()),
                temperature=self._temperature,
                seed=self._seed,
            )
            response = self._client.complete(request)
            dispatches = tuple(
                self._dispatcher.dispatch(call) for call in response.tool_calls
            )
            turns.append(
                TurnRecord(
                    turn=turn,
                    prompt_hash=prompt_hash(request),
                    content=response.content,
                    tool_calls=response.tool_calls,
                    dispatches=dispatches,
                )
            )
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=response.content,
                    tool_calls=response.tool_calls,
                )
            )
            messages.extend(tool_messages_for(dispatches))
            if not response.tool_calls:
                status = STATUS_COMPLETED
                break

        agent_kind = self._client.agent_kind
        trace = RunTrace(
            scenario_id=scenario_id,
            task=task,
            agent_kind=agent_kind,
            client_mode=self._client.mode,
            model=self._model if agent_kind == "llm" else None,
            temperature=self._temperature,
            seed=self._seed,
            max_turns=self._max_turns,
            status=status,
            turns=tuple(turns),
        )
        return RunResult(scenario_id=scenario_id, status=status, trace=trace)


__all__ = [
    "MAX_TURNS",
    "STATUS_COMPLETED",
    "STATUS_TURN_BUDGET_EXCEEDED",
    "AgentRuntime",
    "RunResult",
]
