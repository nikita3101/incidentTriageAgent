"""Build the self-contained item a judge (or a human) sees: alert, claims, resolved evidence and
runbooks. Never includes the golden label."""

from __future__ import annotations

from ..world.context import alert_with_context
from ..world.models import IncidentSnapshot
from ..world.runbooks import RunbookIndex

RECORD_CHARS = 400
RUNBOOK_CHARS = 700


def _record(source: str, ref: str, snap: IncidentSnapshot, runbooks: RunbookIndex) -> str | None:
    if source == "log":
        x = next((x for x in snap.logs if x.id == ref), None)
        return f"{x.ts:%H:%M:%S} {x.level} {x.service}: {x.message}"[:RECORD_CHARS] if x else None
    if source == "change":
        x = next((x for x in snap.changes if x.id == ref), None)
        return f"{x.ts:%H:%M} {x.kind} on {x.service}: {x.summary}"[:RECORD_CHARS] if x else None
    rb = runbooks.get(ref)
    return f"{rb.title}\n{rb.body}"[:RUNBOOK_CHARS] if rb else None


def build_item(
    item_id: str,
    run: str,
    incident_id: str,
    report: dict,
    snap: IncidentSnapshot,
    runbooks: RunbookIndex,
) -> dict:
    alert = alert_with_context(snap)
    evidence = [
        {
            "source": e.get("source"),
            "ref": e.get("ref"),
            "quote": e.get("quote"),
            "record": _record(e.get("source", ""), e.get("ref", ""), snap, runbooks),
        }
        for e in report.get("evidence") or []
    ]
    steps = []
    for s in report.get("next_steps") or []:
        rb = runbooks.get(s.get("runbook_id")) if s.get("runbook_id") else None
        steps.append(
            {
                "text": s.get("text"),
                "runbook_id": s.get("runbook_id"),
                "runbook": f"{rb.title}\n{rb.body}"[:RUNBOOK_CHARS] if rb else None,
            }
        )
    return {
        "item_id": item_id,
        "run": run,
        "incident_id": incident_id,
        "alert": {
            "service": alert.service,
            "title": alert.title,
            "description": alert.description,
            "attached_logs": alert.attached_logs,
        },
        "claims": {
            "severity": report.get("severity"),
            "cause_category": report.get("cause_category"),
            "owning_team": report.get("owning_team"),
            "confidence": report.get("confidence"),
        },
        "evidence": evidence,
        "next_steps": steps,
    }
