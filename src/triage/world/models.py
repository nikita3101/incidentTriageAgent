"""Per-incident snapshot: the frozen world that every tool reads from.

Architectures A, B and C all see exactly the same snapshot, so differences in score come from the
architecture and not from run-to-run variation in the data.
"""

from __future__ import annotations

import gzip
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..schemas import Alert


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LogLine(_M):
    id: str = ""  # assigned by assemble_snapshot, e.g. L00042
    ts: datetime
    service: str
    level: Literal["DEBUG", "INFO", "WARN", "ERROR"]
    trace_id: str | None = None
    message: str


class ChangeRecord(_M):
    id: str = ""  # C001...
    ts: datetime
    service: str
    kind: Literal["deploy", "config"]
    summary: str
    author: str = "ci-bot"


class MetricAlert(_M):
    id: str = ""  # A001...
    ts: datetime
    service: str
    metric: str
    state: Literal["firing", "resolved"]
    description: str


class ExternalStatus(_M):
    provider: str
    status: Literal["operational", "degraded", "major_outage", "maintenance"]
    message: str
    updated_at: datetime


class IncidentSnapshot(_M):
    incident_id: str
    now: datetime
    alert: Alert
    logs: list[LogLine] = Field(default_factory=list)
    changes: list[ChangeRecord] = Field(default_factory=list)
    metric_alerts: list[MetricAlert] = Field(default_factory=list)
    external_status: list[ExternalStatus] = Field(default_factory=list)

    def save(self, path: Path) -> None:
        """Compact JSON; gzip-compressed when the path ends in .gz."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.model_dump_json().encode("utf-8")
        if path.suffix == ".gz":
            data = gzip.compress(data, mtime=0)  # mtime=0 keeps the bytes reproducible
        path.write_bytes(data)

    @classmethod
    def load(cls, path: Path) -> IncidentSnapshot:
        path = Path(path)
        raw = path.read_bytes()
        if path.suffix == ".gz":
            raw = gzip.decompress(raw)
        return cls.model_validate_json(raw.decode("utf-8"))
