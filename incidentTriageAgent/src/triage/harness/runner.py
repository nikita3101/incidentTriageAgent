"""Run an architecture over cases and record reports and traces.

The contract every architecture (A, B, C and the fakes) follows:

    class Architecture(Protocol):
        name: str                      # e.g. "A", "oracle"
        trace_label: Literal["A", "B", "C"]
        allowed_tools: set[str] | None  # None = all tools
        def run(self, alert, toolbox, recorder) -> TriageReport | dict

An architecture only ever sees the alert and a ToolBox, never the label or the snapshot.
A crash, timeout or invalid report is recorded as such and counted as wrong by the scorer.
"""

from __future__ import annotations

import json
import signal
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from ..golden.models import GoldenCase
from ..schemas import Alert, TriageReport
from ..tools import ToolBox
from ..tracing import TraceRecorder
from ..world.context import alert_with_context
from ..world.models import IncidentSnapshot
from ..world.runbooks import RunbookIndex


class Architecture(Protocol):
    name: str
    trace_label: str
    allowed_tools: set[str] | None
    uses_tools: bool

    def run(self, alert: Alert, toolbox: ToolBox, recorder: TraceRecorder) -> Any: ...


class RunTimeout(Exception):
    pass


@contextmanager
def deadline(seconds: float | None) -> Iterator[None]:
    """Wall-clock limit using SIGALRM (POSIX, main thread only; otherwise no limit)."""
    usable = (
        seconds is not None
        and hasattr(signal, "SIGALRM")
        and threading.current_thread() is threading.main_thread()
    )
    if not usable:
        yield
        return

    def _raise(signum, frame):
        raise RunTimeout()

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@dataclass
class RunResult:
    incident_id: str
    repeat: int
    status: str  # ok | error | timeout | invalid
    error: str | None
    report: dict | None
    latency_s: float

    @property
    def trace_case_id(self) -> str:
        return f"{self.incident_id}.r{self.repeat}"


def run_architecture(
    arch: Architecture,
    pairs: list[tuple[GoldenCase, IncidentSnapshot]],
    run_id: str,
    out_dir: Path,
    runbooks: RunbookIndex,
    repeats: int = 1,
    timeout_s: float | None = 120.0,
) -> list[RunResult]:
    out_dir = Path(out_dir)
    results: list[RunResult] = []
    for case, snap in pairs:
        for r in range(repeats):
            cid = f"{case.incident_id}.r{r}"
            recorder = TraceRecorder(run_id, cid, arch.trace_label, out_dir)
            box = ToolBox(snap, runbooks, arch.allowed_tools, arch.name, recorder)
            started = time.perf_counter()
            status, error, report = "ok", None, None
            try:
                with deadline(timeout_s):
                    out = arch.run(
                        alert_with_context(snap), box, recorder
                    )  # same context for A, B, C
                parsed = out if isinstance(out, TriageReport) else TriageReport.model_validate(out)
                report = json.loads(parsed.model_dump_json())
            except ValidationError as exc:
                status, error = "invalid", str(exc)[:300]
            except RunTimeout:
                status, error = "timeout", f"exceeded {timeout_s}s"
            except Exception as exc:  # an architecture bug must not stop the whole run
                status, error = "error", repr(exc)[:300]
            results.append(
                RunResult(case.incident_id, r, status, error, report, time.perf_counter() - started)
            )
    run_dir = out_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(asdict(x)) for x in results]
    (run_dir / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return results
