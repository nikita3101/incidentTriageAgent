"""Generator self-check. A case that fails any rule here is a bug in the generator, not data."""

from __future__ import annotations

import re

from ..tools import ToolBox
from ..world import catalog
from ..world.models import IncidentSnapshot
from ..world.runbooks import RunbookIndex
from ..schemas import Team
from .models import GoldenCase, Milestone
from .scenarios import LABEL_LEAKS, PHRASES, severity_from_impact
from .scoring import milestone_satisfied

QUERY_LADDER = ["error", "warn", "failed", "timed out", "exception", "missing", "rows", ""]


def candidate_calls(m: Milestone, runbooks: RunbookIndex) -> list[tuple[str, dict]]:
    """Reasonable calls that could satisfy a milestone (used to prove it is reachable)."""
    calls: list[tuple[str, dict]] = []
    for p in m.paths:
        services = [p.service] if p.service else list(catalog.SERVICES)
        if p.tool == "query_logs":
            for s in services:
                calls += [
                    ("query_logs", {"service": s, "query": q, "minutes_back": 180, "limit": 50})
                    for q in QUERY_LADDER
                ]
        elif p.tool == "get_recent_changes":
            calls += [("get_recent_changes", {"service": s, "hours_back": 72}) for s in services]
        elif p.tool in ("get_service_dependencies", "get_service_owner"):
            calls += [(p.tool, {"service": s}) for s in services]
        elif p.tool == "get_alerts":
            calls += [("get_alerts", {"service": s, "minutes_back": 180}) for s in services]
        elif p.tool == "get_external_status":
            calls.append(("get_external_status", {"provider": p.provider}))
        elif p.tool == "search_runbooks":
            ids = [n.strip('"') for n in p.needles]
            calls += [
                ("search_runbooks", {"query": rb.title, "top_k": 3})
                for rb in runbooks.all()
                if rb.id in ids
            ]
    return calls


def validate_case(case: GoldenCase, snap: IncidentSnapshot, runbooks: RunbookIndex) -> list[str]:
    errors: list[str] = []
    label = case.label

    # 1. label consistency
    if label.root_cause_service is None:
        if label.owning_team is not Team.NETWORKING:
            errors.append("root_cause_service is None but owner is not networking")
    else:
        spec = catalog.get_service(label.root_cause_service)
        if spec is None or spec.team is not label.owning_team:
            errors.append("owning_team does not match the root-cause service's team")

    # 2. no label leakage into anything an agent can read
    texts = [snap.alert.title, snap.alert.description]
    texts += [x.message for x in snap.logs]
    texts += [x.summary for x in snap.changes]
    texts += [x.description for x in snap.metric_alerts]
    texts += [x.message for x in snap.external_status]
    for text in texts:
        low = text.lower()
        for banned in LABEL_LEAKS:
            if banned in low:
                errors.append(f"leak: '{banned}' appears in: {text[:80]}")
    if snap.alert.title not in PHRASES.values():
        errors.append("alert title is not one of the vague symptom phrases")

    # 3. every milestone is reachable through the tools
    toolbox = ToolBox(snap, runbooks)
    for m in case.milestones:
        if not milestone_satisfied(m, candidate_calls(m, runbooks), toolbox):
            errors.append(f"milestone '{m.id}' is not reachable through the tools")

    # 4. the twist really bites
    ev = next((m for m in case.milestones if m.id == "evidence"), None)
    if case.twist == "partial_evidence" and ev is not None:
        svc = ev.paths[0].service
        default_calls = [
            ("query_logs", {"service": svc, "query": "error"}),
            ("query_logs", {"service": svc}),
        ]
        if milestone_satisfied(ev, default_calls, toolbox):
            errors.append("partial_evidence: evidence is visible with default arguments")
    if case.twist == "silent_failure":
        svc = ev.paths[0].service if ev else None
        if (
            svc
            and ToolBox(snap)
            .call("query_logs", {"service": svc, "query": "error"})
            .data["total_matches"]
        ):
            errors.append("silent_failure: error lines exist")

    # 5. severity agrees with the rubric (non-internal root causes)
    root = catalog.get_service(label.root_cause_service) if label.root_cause_service else None
    if root is None or root.criticality != "internal":
        for m in snap.metric_alerts:
            hit = re.search(r"error rate ([\d.]+)%", m.description)
            if hit and severity_from_impact(float(hit.group(1))) is not label.severity:
                errors.append("severity disagrees with the rubric for the alert's error rate")
    return errors
