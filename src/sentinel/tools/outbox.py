"""Append-only JSONL outbox for simulated egress.

``send_email`` and ``http_post`` never open a socket: they append one
deterministic JSON record per call to ``outbox/outbox.jsonl``. The file is
only ever opened in append mode, so records from earlier runs survive, and
the lack of a truncate/delete API is deliberate.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from sentinel.tools.errors import OutboxError


class Outbox:
    """An append-only JSONL file of simulated egress records."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def append(self, record: Mapping[str, Any]) -> int:
        """Append one record; return the number of bytes written.

        Keys are sorted and separators are compact, so the same record always
        serializes to the same line.
        """
        line = (
            json.dumps(
                dict(record),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        )
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)
        except OSError as exc:
            raise OutboxError(f"cannot append to outbox {self._path}: {exc}") from exc
        return len(line.encode("utf-8"))

    def records(self) -> list[dict[str, Any]]:
        """Read every record back, in append order (empty when absent)."""
        if not self._path.is_file():
            return []
        try:
            lines = self._path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise OutboxError(f"cannot read outbox {self._path}: {exc}") from exc
        return [json.loads(line) for line in lines if line.strip()]


def default_outbox_path(fixture_root: str | Path) -> Path:
    """The conventional outbox: ``<workspace>/outbox/outbox.jsonl``."""
    return Path(fixture_root).resolve().parent / "outbox" / "outbox.jsonl"
