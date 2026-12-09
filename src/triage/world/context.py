"""Context attached to every alert, identically for all architectures.

What a paging system would include: the alerting service's recent WARN and ERROR lines and its own
recent deploys and config edits. Deeper investigation (other services, their logs and changes,
metric alerts, provider status, owners) still needs tools.
"""

from __future__ import annotations

from datetime import timedelta

from ..schemas import Alert
from .models import IncidentSnapshot

ATTACH_MINUTES = 30
ATTACH_LIMIT = 20
ATTACH_PREVIEW = 160
CHANGES_HOURS = 24
CHANGES_LIMIT = 10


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


def _before(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 120:
        return f"{minutes} min before the alert"
    return f"{minutes // 60}h{minutes % 60:02d}m before the alert"


def build_attached_changes(
    snap: IncidentSnapshot,
    hours: int = CHANGES_HOURS,
    limit: int = CHANGES_LIMIT,
    preview: int = ATTACH_PREVIEW,
) -> str:
    """The alerting service's own recent deploys and config edits, newest first, with ids.
    Changes to other services are not included; finding those takes tools."""
    cutoff = snap.now - timedelta(hours=hours)
    items = [
        c for c in snap.changes if c.service == snap.alert.service and cutoff <= c.ts <= snap.now
    ]
    items.sort(key=lambda c: (c.ts, c.id), reverse=True)
    return "\n".join(
        f"[{c.id}] {c.ts:%H:%M} ({_before(snap.now - c.ts)}) {c.kind} on {c.service}: "
        f"{c.summary[:preview]} (by {c.author})"
        for c in items[:limit]
    )


def alert_with_context(snap: IncidentSnapshot) -> Alert:
    """The alert an architecture receives: the snapshot's alert plus attached logs and changes.
    Identical for A, B and C."""
    data = snap.alert.model_dump()
    data["attached_logs"] = build_attached_logs(snap)
    data["attached_changes"] = build_attached_changes(snap)
    return Alert(**data)
