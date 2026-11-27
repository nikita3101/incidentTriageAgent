"""Trajectory recorder. One JSONL line per event; same format for architectures A, B and C."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .schemas import EventType, TraceEvent

PREVIEW_CHARS = 300


class TraceRecorder:
    def __init__(self, run_id: str, case_id: str, architecture: str, out_dir: Path):
        self.run_id = run_id
        self.case_id = case_id
        self.architecture = architecture
        self.path = Path(out_dir) / run_id / f"{case_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._step = 0

    def emit(self, agent: str, event_type: EventType, **fields: Any) -> TraceEvent:
        if fields.get("result_preview") is not None:
            fields["result_preview"] = str(fields["result_preview"])[:PREVIEW_CHARS]
        event = TraceEvent(
            run_id=self.run_id,
            case_id=self.case_id,
            architecture=self.architecture,
            agent=agent,
            step=self._step,
            event_type=event_type,
            timestamp=datetime.now(UTC),
            **fields,
        )
        self._step += 1
        with self.path.open("a", encoding="utf-8") as f:
            f.write(event.model_dump_json() + "\n")
        return event

    @contextmanager
    def timed(self) -> Iterator[dict[str, float]]:
        """Usage: with rec.timed() as t: ...; then pass latency_ms=t['ms']."""
        t: dict[str, float] = {}
        start = time.perf_counter()
        try:
            yield t
        finally:
            t["ms"] = (time.perf_counter() - start) * 1000


def read_trace(path: Path) -> list[TraceEvent]:
    with Path(path).open(encoding="utf-8") as f:
        return [TraceEvent.model_validate_json(line) for line in f if line.strip()]
