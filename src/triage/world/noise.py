"""Seeded background noise: realistic-looking baseline logs and harmless changes.

Design notes (from docs/realism-notes.md):
- Most lines are routine INFO; a small share are WARN. Real incidents are signal buried in noise.
- Background lines never name a cause. Scenario templates (Step 2) add the symptom lines.
- Everything is driven by random.Random(seed) so a seed always rebuilds the same world.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from ..schemas import Alert
from .catalog import PROVIDERS, SERVICES
from .models import (
    ChangeRecord,
    ExternalStatus,
    IncidentSnapshot,
    LogLine,
    MetricAlert,
)

PATHS = ["/v1/cart", "/v1/orders", "/v1/products", "/v1/session", "/v1/profile"]

INFO: dict[str, list[str]] = {
    "api-gateway": [
        "GET {path} 200 {ms}ms",
        "POST {path} 200 {ms}ms",
        "rate limiter ok client={cid}",
        "route table reloaded routes=14",
    ],
    "auth-service": [
        "token issued sub={uid} ttl=900s",
        "token validated sub={uid} {ms}ms",
        "jwks cache refreshed keys=3",
        "session created sub={uid}",
    ],
    "checkout-service": [
        "order {order} created items={n} total={amt}",
        "inventory reserved sku={sku} qty={n}",
        "payment authorised order={order}",
        "cart priced items={n} {ms}ms",
    ],
    "payments-service": [
        "charge authorised order={order} {ms}ms",
        "refund queued order={order}",
        "settlement file generated rows={rows}",
        "idempotency key accepted order={order}",
    ],
    "inventory-service": [
        "stock lookup sku={sku} qty={n} {ms}ms",
        "reservation committed sku={sku}",
        "stock level synced skus={rows}",
        "cache hit sku={sku}",
    ],
    "reporting-pipeline": [
        "batch {batch} started rows={rows}",
        "batch {batch} finished rows={rows} {ms}ms",
        "export written bytes={bytes}",
        "partition dt={dt} loaded rows={rows}",
    ],
}

WARN: dict[str, list[str]] = {
    "api-gateway": [
        "slow upstream response {ms}ms path={path}",
        "client retry observed client={cid}",
    ],
    "auth-service": ["otp delivery retry attempt=2 sub={uid}", "token validation slow {ms}ms"],
    "checkout-service": ["retrying inventory call attempt=2 {ms}ms", "cart price cache miss"],
    "payments-service": ["provider latency high {ms}ms", "charge retry attempt=2 order={order}"],
    "inventory-service": ["slow query {ms}ms table=stock", "reservation retry sku={sku}"],
    "reporting-pipeline": ["late arriving partition dt={dt}", "batch {batch} slower than p95"],
}

# Relative traffic per service (reporting is batchy and quiet).
RATE_MULT = {"api-gateway": 1.5, "reporting-pipeline": 0.3}

DEPLOY_SUMMARIES = [
    "deploy build-{build}: dependency updates and minor fixes",
    "deploy build-{build}: refactor internal cache layer",
    "deploy build-{build}: improve log formatting",
    "deploy build-{build}: update health check endpoint",
]
CONFIG_SUMMARIES = [
    "config: set log retention to 14 days",
    "config: update dashboard labels",
    "config: change metrics scrape interval 15s -> 30s",
    "config: add owner annotation to service descriptor",
]
AUTHORS = ["ci-bot", "a.rao", "m.chen", "s.okafor", "j.silva"]


def _values(rng: random.Random, ts: datetime) -> dict[str, object]:
    return {
        "ms": rng.randint(8, 240),
        "uid": f"u{rng.randint(1000, 9999)}",
        "order": f"o-{rng.randint(100000, 999999)}",
        "sku": f"sku-{rng.randint(100, 999)}",
        "n": rng.randint(1, 5),
        "amt": f"{rng.randint(5, 400)}.{rng.randint(0, 99):02d}",
        "path": rng.choice(PATHS),
        "cid": f"c{rng.randint(100, 999)}",
        "batch": f"b{rng.randint(1, 500)}",
        "rows": rng.randint(1000, 90000),
        "bytes": rng.randint(10_000, 9_000_000),
        "dt": (ts - timedelta(days=rng.randint(0, 2))).strftime("%Y-%m-%d"),
    }


sample_values = _values  # public alias for scenario templates


def background_logs(
    rng: random.Random,
    start: datetime,
    end: datetime,
    per_min: float = 2.0,
    warn_rate: float = 0.07,
) -> list[LogLine]:
    out: list[LogLine] = []
    minutes = int((end - start).total_seconds() // 60)
    for name in SERVICES:
        rate = per_min * RATE_MULT.get(name, 1.0)
        for m in range(minutes):
            count = int(rate) + (1 if rng.random() < rate - int(rate) else 0)
            for _ in range(count):
                ts = start + timedelta(minutes=m, seconds=rng.random() * 60)
                warn = rng.random() < warn_rate
                template = rng.choice((WARN if warn else INFO)[name])
                trace = f"t-{rng.randrange(16**8):08x}" if rng.random() < 0.6 else None
                out.append(
                    LogLine(
                        ts=ts,
                        service=name,
                        level="WARN" if warn else "INFO",
                        trace_id=trace,
                        message=template.format(**_values(rng, ts)),
                    )
                )
    return out


def background_changes(
    rng: random.Random,
    start: datetime,
    end: datetime,
    per_service_per_day: float = 1.0,
) -> list[ChangeRecord]:
    span = (end - start).total_seconds()
    expected = per_service_per_day * span / 86400
    out: list[ChangeRecord] = []
    for name in SERVICES:
        n = int(expected) + (1 if rng.random() < expected - int(expected) else 0)
        for _ in range(n):
            kind = rng.choice(["deploy", "deploy", "config"])
            template = rng.choice(DEPLOY_SUMMARIES if kind == "deploy" else CONFIG_SUMMARIES)
            out.append(
                ChangeRecord(
                    ts=start + timedelta(seconds=rng.random() * span),
                    service=name,
                    kind=kind,
                    summary=template.format(build=rng.randint(1000, 9999)),
                    author=rng.choice(AUTHORS),
                )
            )
    return out


def build_background(
    seed: int,
    now: datetime,
    log_minutes: int = 180,
    change_hours: int = 72,
    log_rate_per_min: float = 2.0,
) -> tuple[list[LogLine], list[ChangeRecord]]:
    """Baseline world for one incident. Logs and changes use independent random streams."""
    logs = background_logs(
        random.Random(f"{seed}:logs"),
        now - timedelta(minutes=log_minutes),
        now,
        per_min=log_rate_per_min,
    )
    changes = background_changes(
        random.Random(f"{seed}:changes"), now - timedelta(hours=change_hours), now
    )
    return logs, changes


def all_operational(now: datetime) -> list[ExternalStatus]:
    return [
        ExternalStatus(
            provider=p,
            status="operational",
            message="All systems operational",
            updated_at=now - timedelta(hours=6),
        )
        for p in PROVIDERS
    ]


def assemble_snapshot(
    incident_id: str,
    now: datetime,
    alert: Alert,
    logs: list[LogLine],
    changes: list[ChangeRecord],
    metric_alerts: list[MetricAlert] | None = None,
    external_status: list[ExternalStatus] | None = None,
) -> IncidentSnapshot:
    """Sort everything by time and assign stable ids (L00001, C001, A001)."""
    logs = sorted(logs, key=lambda x: (x.ts, x.service))
    for i, line in enumerate(logs, 1):
        line.id = f"L{i:05d}"
    changes = sorted(changes, key=lambda x: (x.ts, x.service))
    for i, change in enumerate(changes, 1):
        change.id = f"C{i:03d}"
    metric_alerts = sorted(metric_alerts or [], key=lambda x: (x.ts, x.service))
    for i, ma in enumerate(metric_alerts, 1):
        ma.id = f"A{i:03d}"

    status = {s.provider: s for s in all_operational(now)}
    for s in external_status or []:
        status[s.provider] = s

    return IncidentSnapshot(
        incident_id=incident_id,
        now=now,
        alert=alert,
        logs=logs,
        changes=changes,
        metric_alerts=metric_alerts,
        external_status=list(status.values()),
    )
