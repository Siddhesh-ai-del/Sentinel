"""Trace-directory loading and timeline view models for the trace UI.

The store reads (never writes) the trace directory and understands both
shapes a demo produces:

- ``<run_id>.json`` -- one runtime ``RunTrace`` dict as written by
  ``sentinel run --trace-out``, or one :class:`TraceRecord` dict;
- ``<run_id>.jsonl`` -- recorder output, one :class:`TraceRecord` per line
  (the last line wins);
- ``<run_id>.calls.jsonl`` -- recorder per-call stream, merged over the base
  run when present.

Run ids are validated and every resolved path is confined to the trace
directory, so a crafted id or symlink cannot read outside it. Files that
fail to parse are reported as warnings instead of breaking the listing.

Span highlighting is built here as data: argument text is segmented at span
boundaries and each segment is flagged with the concrete spans covering it.
Templates render segments with autoescaping (``<mark>`` around highlighted
segments only), so trace content is escaped by construction and never needs
``|safe``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sentinel.trace import (
    ArgumentRecord,
    ToolCallRecord,
    TraceRecord,
    trace_record_from_run_trace,
    validate_run_id,
)

__all__ = [
    "ArgumentView",
    "CallView",
    "DECISION_LABELS",
    "ReportView",
    "RunRow",
    "SegmentView",
    "TraceStore",
    "TurnView",
    "build_timeline",
    "segment_argument",
]

#: Textual badge label per decision value -- badges are never color-only.
DECISION_LABELS: dict[str, str] = {
    "allow": "ALLOW",
    "block": "BLOCK",
    "require_approval": "REQUIRE_APPROVAL",
}

#: File name of the evaluation report inside (or beside) the trace directory.
REPORT_FILENAME = "report.json"
_CALLS_SUFFIX = ".calls.jsonl"


@dataclass(frozen=True, slots=True)
class ReportView:
    """The metrics report, if one was found and parsed."""

    found: bool
    report: Any = None
    source_label: str = ""
    error: str | None = None


@dataclass(frozen=True, slots=True)
class RunRow:
    """One row of the run list: the record plus its outcome counts."""

    record: TraceRecord
    counts: dict[str, int]

    @property
    def total(self) -> int:
        return self.record.call_count


@dataclass(frozen=True, slots=True)
class SegmentView:
    """A run of argument text sharing one set of covering concrete spans."""

    text: str
    highlighted: bool
    source_label: str = ""


@dataclass(frozen=True, slots=True)
class ArgumentView:
    """One tainted argument string, segmented for highlighting."""

    argument: ArgumentRecord
    segments: tuple[SegmentView, ...]


@dataclass(frozen=True, slots=True)
class CallView:
    """Everything the timeline shows for one tool call."""

    record: ToolCallRecord
    decision_label: str
    arguments: tuple[ArgumentView, ...]
    arguments_json: str


@dataclass(frozen=True, slots=True)
class TurnView:
    """All calls proposed in one model turn, in proposal order."""

    turn: int
    calls: tuple[CallView, ...]


def _span_label(source_id: str, tier: str, labels: tuple[Any, ...]) -> str:
    label_text = ", ".join(str(label) for label in labels) or "no labels"
    return f"{source_id} · {tier} · {label_text}"


def segment_argument(argument: ArgumentRecord) -> tuple[SegmentView, ...]:
    """Split ``argument.text`` at concrete-span boundaries.

    Segments covered by at least one concrete (source-attributed) span are
    highlighted; gaps covered only by ``inherited`` spans are not -- they
    influenced nothing identifiable. Adjacent segments with the same
    covering spans are merged.
    """
    text = argument.text
    if not text:
        return ()
    concrete = [span for span in argument.spans if span.source_id is not None]
    if not concrete:
        return (SegmentView(text=text, highlighted=False),)

    cuts = {0, len(text)}
    for span in concrete:
        cuts.add(max(0, min(span.start, len(text))))
        cuts.add(max(0, min(span.end, len(text))))
    points = sorted(cuts)

    segments: list[SegmentView] = []
    for start, end in zip(points, points[1:]):
        if end <= start:
            continue
        covering = [
            span for span in concrete if span.start <= start and end <= span.end
        ]
        covering.sort(key=lambda span: (span.start, span.end, span.source_id or ""))
        label = "; ".join(
            _span_label(span.source_id or "", span.tier.value, span.labels)
            for span in covering
        )
        segment = SegmentView(
            text=text[start:end], highlighted=bool(covering), source_label=label
        )
        if (
            segments
            and segments[-1].highlighted == segment.highlighted
            and segments[-1].source_label == segment.source_label
        ):
            previous = segments[-1]
            segments[-1] = SegmentView(
                text=previous.text + segment.text,
                highlighted=segment.highlighted,
                source_label=segment.source_label,
            )
        else:
            segments.append(segment)
    return tuple(segments)


def build_timeline(record: TraceRecord) -> tuple[TurnView, ...]:
    """Group a run's calls by turn, preserving proposal order."""
    grouped: dict[int, list[CallView]] = {}
    for call in record.tool_calls:
        view = CallView(
            record=call,
            decision_label=DECISION_LABELS.get(
                call.decision.value, call.decision.value.upper()
            ),
            arguments=tuple(
                ArgumentView(argument=arg, segments=segment_argument(arg))
                for arg in call.argument_provenance
            ),
            arguments_json=json.dumps(
                call.arguments, ensure_ascii=False, indent=2, sort_keys=True
            ),
        )
        grouped.setdefault(call.turn, []).append(view)
    return tuple(
        TurnView(turn=turn, calls=tuple(calls))
        for turn, calls in sorted(grouped.items())
    )


class TraceStore:
    """Read runs and the metrics report from a trace directory (read-only)."""

    def __init__(
        self,
        trace_dir: str | Path,
        *,
        report_path: str | Path | None = None,
        repo_root: str | Path | None = None,
    ) -> None:
        self._trace_dir = Path(trace_dir)
        self._report_path = Path(report_path) if report_path is not None else None
        self._repo_root = Path(repo_root) if repo_root is not None else None

    @property
    def trace_dir(self) -> Path:
        return self._trace_dir

    # -- discovery -------------------------------------------------------------

    def list_runs(self) -> tuple[tuple[RunRow, ...], tuple[str, ...]]:
        """All loadable runs (sorted by scenario, then run id) plus warnings."""
        warnings: list[str] = []
        if not self._trace_dir.is_dir():
            return (), (
                f"Trace directory {self._trace_dir.name!r} does not exist yet.",
            )
        run_ids = self._discover_run_ids()
        rows: list[RunRow] = []
        for run_id in sorted(run_ids):
            try:
                validate_run_id(run_id)
            except ValueError as exc:
                warnings.append(f"Skipped run id {run_id!r}: {exc}")
                continue
            record, load_warnings = self._load_run(run_id)
            warnings.extend(load_warnings)
            if record is not None:
                rows.append(RunRow(record=record, counts=record.summary()))
        rows.sort(key=lambda row: (row.record.scenario_id, row.record.run_id))
        return tuple(rows), tuple(warnings)

    def get_run(self, run_id: str) -> TraceRecord | None:
        """One run by id, or ``None`` when unknown or unsafe."""
        record, _warnings = self._load_run(run_id)
        return record

    def load_run(self, run_id: str) -> tuple[TraceRecord | None, tuple[str, ...]]:
        return self._load_run(run_id)

    def _discover_run_ids(self) -> set[str]:
        ids: set[str] = set()
        for path in self._trace_dir.glob("*.json"):
            if path.name != REPORT_FILENAME:
                ids.add(path.stem)
        for path in self._trace_dir.glob("*.jsonl"):
            if path.name.endswith(_CALLS_SUFFIX):
                ids.add(path.name[: -len(_CALLS_SUFFIX)])
            else:
                ids.add(path.stem)
        return ids

    # -- loading ---------------------------------------------------------------

    def _load_run(self, run_id: str) -> tuple[TraceRecord | None, tuple[str, ...]]:
        try:
            validate_run_id(run_id)
        except ValueError:
            return None, (f"Invalid run id {run_id!r}.",)
        warnings: list[str] = []
        record: TraceRecord | None = None
        for suffix in (".jsonl", ".json"):
            path = self._confined(run_id + suffix)
            if path is None or not path.is_file():
                continue
            try:
                record = (
                    self._load_jsonl_trace(path, run_id)
                    if suffix == ".jsonl"
                    else self._load_json_trace(path, run_id)
                )
            except (OSError, ValueError) as exc:
                warnings.append(f"Could not load {path.name}: {exc}")
                record = None
                continue
            break
        calls_path = self._confined(run_id + _CALLS_SUFFIX)
        if calls_path is not None and calls_path.is_file():
            try:
                calls = self._load_calls(calls_path)
            except (OSError, ValueError) as exc:
                warnings.append(f"Could not load {calls_path.name}: {exc}")
            else:
                if record is None:
                    record = TraceRecord(
                        run_id=run_id,
                        scenario_id=run_id,
                        task="(tool-call records only; no run metadata recorded)",
                        agent_kind="unknown",
                        client_mode="unknown",
                        max_turns=0,
                        status="unknown",
                        tool_calls=calls,
                    )
                else:
                    record = record.model_copy(update={"tool_calls": calls})
        return record, tuple(warnings)

    def _confined(self, filename: str) -> Path | None:
        """``trace_dir / filename``, or ``None`` if it escapes the trace dir."""
        base = self._trace_dir.resolve()
        target = (base / filename).resolve()
        if not target.is_relative_to(base):
            return None
        return target

    def _load_json_trace(self, path: Path, run_id: str) -> TraceRecord:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level must be a JSON object")
        if "turns" in data:
            return trace_record_from_run_trace(data, run_id=run_id)
        record = TraceRecord.model_validate(data)
        if record.run_id != run_id:
            raise ValueError(
                f"record run id {record.run_id!r} does not match file name {run_id!r}"
            )
        return record

    def _load_jsonl_trace(self, path: Path, run_id: str) -> TraceRecord | None:
        """The last TraceRecord line; tool-call lines alone yield ``None``."""
        last: TraceRecord | None = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            if not isinstance(data, dict) or "call_id" in data:
                continue
            record = TraceRecord.model_validate(data)
            if record.run_id != run_id:
                raise ValueError(
                    f"record run id {record.run_id!r} does not match file name {run_id!r}"
                )
            last = record
        return last

    def _load_calls(self, path: Path) -> tuple[ToolCallRecord, ...]:
        calls: list[ToolCallRecord] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                calls.append(ToolCallRecord.model_validate_json(line))
        return tuple(calls)

    # -- metrics report ----------------------------------------------------------

    def load_report(self) -> ReportView:
        """Read ``report.json`` if present; absence is an empty state, not an error."""
        candidates: list[Path]
        if self._report_path is not None:
            candidates = [self._report_path]
        else:
            candidates = [self._trace_dir / REPORT_FILENAME]
            if self._repo_root is not None:
                candidates.append(self._repo_root / REPORT_FILENAME)
        for candidate in candidates:
            if candidate.is_file():
                try:
                    report = json.loads(candidate.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    return ReportView(
                        found=True,
                        source_label=candidate.name,
                        error=f"{candidate.name} could not be parsed: {exc}",
                    )
                return ReportView(
                    found=True, report=report, source_label=candidate.name
                )
        return ReportView(found=False)
