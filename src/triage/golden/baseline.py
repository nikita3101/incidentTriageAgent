"""Deliberately dumb baseline, used to check the golden set is not too easy.

Sees only what a naive first look would: the alert text, the WARN/ERROR lines of the alerting
service in the last hour, and that service's changes from the last day. Keyword lists were written
before looking at results and are NOT tuned to the data. Owner = owner of the alerting service.
Severity = always P2.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from ..schemas import CauseCategory, Severity
from ..world import catalog
from ..world.models import IncidentSnapshot
from .models import GoldenCase

KEYWORDS: dict[CauseCategory, list[str]] = {
    CauseCategory.BAD_DEPLOY: [
        "exception",
        "nullpointer",
        "typeerror",
        "keyerror",
        "unhandled",
        "500",
    ],
    CauseCategory.CONFIG_CHANGE: ["config", "timed out", "refused", "limit", "flag", "rejected"],
    CauseCategory.DEPENDENCY_FAILURE: [
        "restarting",
        "readiness",
        "unavailable",
        "read-only",
        "replica",
    ],
    CauseCategory.RESOURCE_EXHAUSTION: ["pool", "memory", "no space", "disk", "exhausted", "queue"],
    CauseCategory.DATA_ISSUE: ["column", "schema", "relation", "missing", "migration", "rows"],
    CauseCategory.NETWORK: ["resolve", "dns", "lookup", "reset", "unreachable", "packet"],
    CauseCategory.EXPIRED_CREDENTIAL: ["expired", "certificate", "x509", "tls", "handshake", "401"],
    CauseCategory.THIRD_PARTY_OUTAGE: ["provider", "circuit breaker", "payco", "smsflow", "503"],
}


def observed_text(snap: IncidentSnapshot) -> str:
    svc = snap.alert.service
    parts = [snap.alert.title, snap.alert.description]
    hour = snap.now - timedelta(minutes=60)
    parts += [
        x.message
        for x in snap.logs
        if x.service == svc and x.ts >= hour and x.level in ("WARN", "ERROR")
    ]
    day = snap.now - timedelta(hours=24)
    parts += [c.summary for c in snap.changes if c.service == svc and c.ts >= day]
    return " ".join(parts).lower()


def predict(snap: IncidentSnapshot) -> tuple[Severity, CauseCategory, str]:
    text = observed_text(snap)
    scores = {c: sum(text.count(k) for k in kws) for c, kws in KEYWORDS.items()}
    cause = max(scores, key=lambda c: scores[c])  # ties resolve to the earliest category
    return Severity.P2, cause, catalog.get_service(snap.alert.service).team.value


def evaluate(pairs: list[tuple[GoldenCase, IncidentSnapshot]]) -> dict[str, dict[str, float]]:
    buckets: dict[str, list[tuple[bool, bool, bool, bool]]] = defaultdict(list)
    for case, snap in pairs:
        sev, cause, owner = predict(snap)
        row = (
            abs(sev.level - case.label.severity.level) <= 1,
            sev is case.label.severity,
            cause is case.label.cause_category,
            owner == case.label.owning_team.value,
        )
        for key in ("all", case.tier, case.split):
            buckets[key].append(row)
    names = ("sev_within_1", "sev_exact", "cause", "owner")
    return {
        k: {"n": len(rows), **{n: sum(r[i] for r in rows) / len(rows) for i, n in enumerate(names)}}
        for k, rows in buckets.items()
    }
