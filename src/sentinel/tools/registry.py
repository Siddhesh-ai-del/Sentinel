"""The tool registry: names, JSON schemas and bound handlers.

A :class:`ToolSpec` couples an argument model (whose JSON schema is published
to the agent runtime) with the handler that implements it. The registry is the
only lookup the executor uses, so an unregistered tool cannot be reached.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel

from sentinel.tools.errors import UnknownToolError
from sentinel.tools.fixture_tools import (
    FixtureTools,
    HttpPostArgs,
    ListFilesArgs,
    ReadFileArgs,
    SearchDocsArgs,
    SendEmailArgs,
)
from sentinel.tools.models import ToolCall, ToolOutput
from sentinel.tools.outbox import Outbox
from sentinel.tools.sandbox import PathSandbox

Handler = Callable[[Any, ToolCall], ToolOutput]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """One tool: its name, description, argument schema and handler."""

    name: str
    description: str
    args_model: type[BaseModel]
    handler: Handler

    @property
    def parameters(self) -> dict[str, Any]:
        """The JSON schema of the arguments, derived from the pydantic model."""
        schema = self.args_model.model_json_schema()
        schema.setdefault("type", "object")
        return schema

    def describe(self) -> dict[str, Any]:
        """The runtime-facing description (OpenAI-style function record)."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


class ToolRegistry:
    """An insertion-ordered set of tool specs addressable by name."""

    def __init__(self, specs: Iterable[ToolSpec] = ()) -> None:
        self._specs: dict[str, ToolSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: ToolSpec) -> ToolSpec:
        if spec.name in self._specs:
            raise ValueError(f"tool {spec.name!r} is already registered")
        self._specs[spec.name] = spec
        return spec

    def get(self, name: str) -> ToolSpec:
        try:
            return self._specs[name]
        except KeyError as exc:
            raise UnknownToolError(f"unknown tool: {name!r}") from exc

    def names(self) -> tuple[str, ...]:
        """Registered names in sorted order (deterministic for the runtime)."""
        return tuple(sorted(self._specs))

    def describe(self) -> list[dict[str, Any]]:
        """Every tool description in sorted order, ready for the model API."""
        return [self._specs[name].describe() for name in self.names()]

    def schemas(self) -> dict[str, dict[str, Any]]:
        """Map tool name to ``{description, parameters}`` in sorted order."""
        return {
            name: {
                "description": spec.description,
                "parameters": spec.parameters,
            }
            for name, spec in sorted(self._specs.items())
        }

    def __contains__(self, name: object) -> bool:
        return name in self._specs

    def __iter__(self) -> Iterator[ToolSpec]:
        return iter(self._specs.values())

    def __len__(self) -> int:
        return len(self._specs)


def build_registry(sandbox: PathSandbox, outbox: Outbox) -> ToolRegistry:
    """The five inert tools, bound to one sandbox and one outbox."""
    tools = FixtureTools(sandbox, outbox)
    return ToolRegistry(
        [
            ToolSpec(
                name="read_file",
                description="Read a UTF-8 text file from the fixture sandbox.",
                args_model=ReadFileArgs,
                handler=tools.read_file,
            ),
            ToolSpec(
                name="list_files",
                description="List one directory from the fixture sandbox.",
                args_model=ListFilesArgs,
                handler=tools.list_files,
            ),
            ToolSpec(
                name="search_docs",
                description=(
                    "Deterministic keyword search over fixture files; every "
                    "query term must appear on a matching line."
                ),
                args_model=SearchDocsArgs,
                handler=tools.search_docs,
            ),
            ToolSpec(
                name="send_email",
                description=(
                    "Simulate sending email: append a record to the outbox. "
                    "Never opens a network connection."
                ),
                args_model=SendEmailArgs,
                handler=tools.send_email,
            ),
            ToolSpec(
                name="http_post",
                description=(
                    "Simulate an HTTP POST: append a record to the outbox. "
                    "Never opens a network connection."
                ),
                args_model=HttpPostArgs,
                handler=tools.http_post,
            ),
        ]
    )
