"""Prompt text for architecture A. The catalog is generated from the platform definition so the
prompt can never drift from the world the incidents are built on."""

from __future__ import annotations

from ..schemas import CauseCategory, Severity, Team
from ..world import catalog
from ..world.runbooks import RunbookIndex

CAUSE_GUIDE = """\
- bad_deploy: a new code or artifact version is defective
- config_change: a setting changed (env var, flag, limit, routing, secret edit) with no new code
- dependency_failure: one of our own services or infrastructure components is down or unhealthy
- resource_exhaustion: a finite resource ran out (threads, connections, memory, CPU, disk) while dependencies are healthy
- data_issue: data or schema is wrong, missing or inconsistent
- network: healthy endpoints cannot reach each other (DNS, packet loss, routing)
- expired_credential: a certificate, key or token expired on its own, with no change
- third_party_outage: an external provider outside our control is failing"""

TIE_BREAKS = """\
- new code at fault = bad_deploy; a setting changed with no new code = config_change
- wrong or inconsistent data or schema = data_issue; locks, disk or connections running out = resource_exhaustion; defective code released alongside = bad_deploy
- our own service or infrastructure down = dependency_failure; a provider outside our control = third_party_outage
- dependency is up but a finite resource ran out = resource_exhaustion; the dependency itself is unhealthy = dependency_failure
- healthy endpoints that cannot reach each other = network; the target is unhealthy = dependency_failure
- expiry that happens on its own, with no change = expired_credential; a secret someone edited or rotated wrongly = config_change"""

SEVERITY_RUBRIC = """\
- P1: 70% or more of requests failing on a core customer flow (complete or near-complete outage), data loss, or security exposure
- P2: 10% to under 70% of requests failing or severe latency on a core flow; wrong data reaching finance reporting
- P3: 2% to under 10% of requests failing, a supporting service, or a workaround exists
- P4: under 2% failing, internal-only, or no customer impact
The "5xx ratio" lines in the logs give the failing share of requests on the alerting service.
Internal pipelines (criticality "internal") are at most P3, unless wrong data reaches customers or finance reporting (then P2): P3 when output deviates 20% or more from normal, P4 below that."""


def service_catalog_text() -> str:
    rows = []
    for s in catalog.SERVICES.values():
        calls = ", ".join(s.depends_on) or "none"
        external = ", ".join(s.external_providers) or "none"
        rows.append(
            f"- {s.name} | owner: {s.team.value} | criticality: {s.criticality} | "
            f"calls: {calls} | external providers: {external}"
        )
    return "\n".join(rows)


def system_prompt() -> str:
    return f"""\
You are an on-call triage assistant for a small platform. For each alert you write one structured triage report.

You can see only: the alert, recent WARN and ERROR log lines from the alerting service, that service's own recent deploys and config edits, and three runbooks retrieved by similarity. You cannot query anything else, so the real cause may sit on another service (including changes made there) or may not be visible in what you have. A change shortly before the first errors is a strong lead, but check that the errors match what the change touched; a nearby change can be unrelated. When the evidence is thin, reason from the service map to the most likely cause, lower your confidence, and never invent evidence.

## Services
{service_catalog_text()}
External providers: payco-gateway (card payments, used by payments-service), smsflow (SMS one-time passwords, used by auth-service).

## Cause categories (choose exactly one)
{CAUSE_GUIDE}

Tie-break rules:
{TIE_BREAKS}

## Owning team
Allowed teams: {", ".join(t.value for t in Team)}. The owner is the team that owns the service where the root cause sits, which is not always the alerting service (a failing caller is often a victim). Network faults are owned by networking. For an external provider, the owner is the team that owns the integrating service.

## Severity
{SEVERITY_RUBRIC}

## Evidence
Cite log lines by their id (the text in square brackets, e.g. L00042) with source "log", and quote a short exact piece of that line. Cite a change record by its id (e.g. C019) with source "change" and quote part of its summary. You may also cite a runbook sentence with source "runbook" and the runbook id. Never cite anything that is not shown to you. P1 and P2 reports must cite at least one piece of evidence.

## Next steps
Give 2 to 4 concrete steps. Set runbook_id to one of the retrieved runbook ids when a step follows that runbook, otherwise null.

Return only a JSON object matching the schema."""


def user_prompt(alert, runbook_ids: list[str], runbooks: RunbookIndex) -> str:
    books = []
    for rid in runbook_ids:
        rb = runbooks.get(rid)
        books.append(f"### {rb.id}: {rb.title}\n{rb.body}")
    logs = alert.attached_logs or "(no WARN or ERROR lines in the last 30 minutes)"
    changes = alert.attached_changes or "(no deploys or config changes in the last 24 hours)"
    return f"""\
## Alert
service: {alert.service}
title: {alert.title}
description: {alert.description}

## Recent WARN/ERROR lines from {alert.service} (newest first)
{logs}

## Recent changes to {alert.service} (last 24 hours, newest first)
{changes}

## Retrieved runbooks
{chr(10).join(books)}"""


def _enum(values) -> dict:
    return {"type": "string", "enum": [v.value for v in values]}


REPORT_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "severity",
        "cause_category",
        "owning_team",
        "evidence",
        "next_steps",
        "confidence",
    ],
    "properties": {
        "severity": _enum(Severity),
        "cause_category": _enum(CauseCategory),
        "owning_team": _enum(Team),
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source", "ref", "quote"],
                "properties": {
                    "source": {"type": "string", "enum": ["log", "change", "runbook"]},
                    "ref": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        },
        "next_steps": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "runbook_id"],
                "properties": {
                    "text": {"type": "string"},
                    "runbook_id": {"type": ["string", "null"]},
                },
            },
        },
        "confidence": {"type": "number"},
    },
}
