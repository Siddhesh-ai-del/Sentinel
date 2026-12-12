"""The append-only JSONL recorder for validated trace records.

One JSON object per line, files opened in append mode only: recording a run
twice yields two lines, never a truncated file. Every record is validated
through the pydantic models *before* the file is touched, so an invalid or
partial record raises and leaves the store byte-for-byte unchanged -- the
file is not even created.

Layout inside the trace directory:

- ``<run_id>.jsonl`` -- one :class:`TraceRecord` per line (full-run snapshots);
- ``<run_id>.calls.jsonl`` -- one :class:`ToolCallRecord` per line (the
  per-call stream for a run).

Run ids pass :func:`validate_run_id` and the resolved target path is checked
to stay inside the trace directory, so a hostile id cannot escape it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from sentinel.trace.models import ToolCallRecord, TraceRecord, validate_run_id

__all__ = ["JsonlTraceRecorder", "TraceRecorder"]


class TraceRecorder:
    """Append validated trace records as JSON lines under one directory."""

    def __init__(self, directory: str | Path) -> None:
        self._directory = Path(directory)

    @property
    def directory(self) -> Path:
        return self._directory

    # -- paths ---------------------------------------------------------------

    def trace_path(self, run_id: str) -> Path:
        """The ``<run_id>.jsonl`` path for full-run records (validated, confined)."""
        return self._confined_path(f"{validate_run_id(run_id)}.jsonl")

    def tool_calls_path(self, run_id: str) -> Path:
        """The ``<run_id>.calls.jsonl`` path for per-call records."""
        return self._confined_path(f"{validate_run_id(run_id)}.calls.jsonl")

    def _confined_path(self, filename: str) -> Path:
        base = self._directory.resolve()
        target = (base / filename).resolve()
        if not target.is_relative_to(base):
            raise ValueError(f"trace path {filename!r} escapes the trace directory")
        return target

    # -- writing ---------------------------------------------------------------

    def append(
        self,
        record: TraceRecord | ToolCallRecord | Mapping[str, Any],
        *,
        run_id: str | None = None,
    ) -> Path:
        """Validate ``record`` and append it as one JSON line; return the path.

        Mappings are detected by shape: a mapping with ``tool_calls`` or
        ``run_id`` is a trace record, anything else is a tool-call record
        (which therefore needs ``run_id`` to name its file). Validation
        errors propagate *before* anything is written.

        Raises:
            pydantic.ValidationError: if the record is invalid or partial.
            ValueError: if a tool-call record has no ``run_id``, the ids
                disagree, or a run id is unsafe.
            TypeError: if ``record`` is neither a model nor a mapping.
        """
        if isinstance(record, TraceRecord):
            if run_id is not None and validate_run_id(run_id) != record.run_id:
                raise ValueError(
                    f"run_id {run_id!r} does not match the record's run id "
                    f"{record.run_id!r}"
                )
            validated_trace = TraceRecord.model_validate(record.model_dump(mode="json"))
            return self._append_line(
                self.trace_path(validated_trace.run_id), validated_trace
            )
        if isinstance(record, ToolCallRecord):
            if run_id is None:
                raise ValueError("run_id is required to append a ToolCallRecord")
            validated_call = ToolCallRecord.model_validate(
                record.model_dump(mode="json")
            )
            return self._append_line(self.tool_calls_path(run_id), validated_call)
        if isinstance(record, Mapping):
            data = dict(record)
            if "tool_calls" in data or "run_id" in data:
                validated_trace = TraceRecord.model_validate(data)
                if (
                    run_id is not None
                    and validate_run_id(run_id) != validated_trace.run_id
                ):
                    raise ValueError(
                        f"run_id {run_id!r} does not match the record's run id "
                        f"{validated_trace.run_id!r}"
                    )
                return self._append_line(
                    self.trace_path(validated_trace.run_id), validated_trace
                )
            validated_call = ToolCallRecord.model_validate(data)
            if run_id is None:
                raise ValueError("run_id is required to append a ToolCallRecord")
            return self._append_line(self.tool_calls_path(run_id), validated_call)
        raise TypeError(
            f"record must be a TraceRecord, ToolCallRecord or mapping, "
            f"got {type(record).__name__}"
        )

    def append_trace(self, record: TraceRecord | Mapping[str, Any]) -> Path:
        """Validate and append one full-run :class:`TraceRecord`."""
        validated = (
            record
            if isinstance(record, TraceRecord)
            else TraceRecord.model_validate(record)
        )
        return self.append(validated)

    def append_tool_call(
        self, run_id: str, record: ToolCallRecord | Mapping[str, Any]
    ) -> Path:
        """Validate and append one :class:`ToolCallRecord` to a run's call stream."""
        validated = (
            record
            if isinstance(record, ToolCallRecord)
            else ToolCallRecord.model_validate(record)
        )
        return self.append(validated, run_id=run_id)

    def _append_line(self, path: Path, record: TraceRecord | ToolCallRecord) -> Path:
        line = record.model_dump_json() + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        return path

    # -- reading ---------------------------------------------------------------

    def read_trace(self, run_id: str) -> TraceRecord | None:
        """The last full-run record for ``run_id``, or ``None`` if none was recorded."""
        path = self.trace_path(run_id)
        if not path.is_file():
            return None
        last: TraceRecord | None = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                last = TraceRecord.model_validate_json(line)
        return last

    def read_tool_calls(self, run_id: str) -> tuple[ToolCallRecord, ...]:
        """Every recorded tool-call record for ``run_id``, in append order."""
        path = self.tool_calls_path(run_id)
        if not path.is_file():
            return ()
        return tuple(
            ToolCallRecord.model_validate_json(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )


#: Descriptive alias: the recorder is JSONL-only by design.
JsonlTraceRecorder = TraceRecorder
