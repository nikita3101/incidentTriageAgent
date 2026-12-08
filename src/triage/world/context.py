"""Context attached to every alert, identically for all architectures.

The attached logs are what a paging system would include: the alerting service's recent WARN and
ERROR lines. Deeper investigation (other services, changes, owners) still needs tools.
"""

from __future__ import annotations

from datetime import timedelta

from ..schemas import Alert
from .models import IncidentSnapshot

ATTACH_MINUTES = 30
ATTACH_LIMIT = 20
ATTACH_PREVIEW = 160


def build_attached_logs(
    snap: IncidentSnapshot,
    minutes: int = ATTACH_MINUTES,
    limit: int = ATTACH_LIMIT,
    preview: int = ATTACH_PREVIEW,
) -> str:
    """Newest first, one line each: `[L00042] 14:07:31 ERROR service: message` (ids allow citing)."""
    cutoff = snap.now - timedelta(minutes=minutes)
    lines = [
        x
        for x in snap.logs
        if x.service == snap.alert.service
        and cutoff <= x.ts <= snap.now
        and x.level in ("WARN", "ERROR")
    ]
    lines.sort(key=lambda x: (x.ts, x.id), reverse=True)
    return "\n".join(
        f"[{x.id}] {x.ts:%H:%M:%S} {x.level} {x.service}: {x.message[:preview]}"
        for x in lines[:limit]
    )


def alert_with_context(snap: IncidentSnapshot) -> Alert:
    """The alert an architecture receives: the snapshot's alert plus the attached logs."""
    data = snap.alert.model_dump()
    data["attached_logs"] = build_attached_logs(snap)
    return Alert(**data)
