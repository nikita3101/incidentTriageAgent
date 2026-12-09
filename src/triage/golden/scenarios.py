"""Scenario templates: one family per cause category, built so the label is correct by construction.

Each variant plants symptom evidence (logs, a change record, metric alerts or an external status)
around a seeded background world, picks the alerting service (the symptom is often one or two hops
away from the root cause), adds tier-specific noise and decoys, and writes the label plus the
milestones an agent should establish. Tiers describe the distance between symptom and cause.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from ..schemas import Alert, CauseCategory, Severity, Team
from ..world import catalog
from ..world.models import ChangeRecord, ExternalStatus, LogLine, MetricAlert
from ..world.noise import WARN, sample_values
from .models import GoldenLabel, Milestone, PathSpec

BASE_NOW = datetime(2026, 11, 10, 8, 0, tzinfo=UTC)

PHRASES = {
    "avail": "Service Availability Disruption",
    "perf": "Service Performance Degradation",
    "partial": "Partial Service Unreachability",
}
IMPACT_RANGE = {
    Severity.P1: (75.0, 100.0),
    Severity.P2: (12.0, 55.0),
    Severity.P3: (3.0, 9.0),
    Severity.P4: (0.5, 1.8),
}
HANDLERS = ["POST /v1/orders", "POST /v1/reservations", "GET /v1/cart", "POST /v1/session"]
FLAGS = ["new_pricing_engine", "strict_address_validation", "async_reservation"]
LABEL_LEAKS = [
    "bad deploy", "bad_deploy", "config_change", "misconfig", "root cause", "resource_exhaustion",
    "data_issue", "third_party", "expired_credential", "dependency_failure",
]  # fmt: skip


def severity_from_impact(pct: float) -> Severity:
    """Rubric for non-internal services: share of customer requests failing."""
    if pct >= 70:
        return Severity.P1
    if pct >= 10:
        return Severity.P2
    if pct >= 2:
        return Severity.P3
    return Severity.P4


# --------------------------------------------------------------------------------------------
# Variant definitions (data-driven). Placeholders: {dep} service one hop toward the root, {up}
# the root's own dependency, {callee} target of a network fault, {build}, {flag}, {handler}, plus
# the noise placeholders (ms, path, cid, n, ...).
# --------------------------------------------------------------------------------------------

V: dict[CauseCategory, list[dict[str, Any]]] = {
    CauseCategory.BAD_DEPLOY: [
        dict(
            name="regression",
            roots=["checkout-service", "inventory-service", "payments-service", "auth-service"],
            explicit=[
                "unhandled exception in {handler}: NullPointerException at OrderMapper.map(line 88)",
                "unhandled exception in {handler}: ArithmeticException: division by zero in PriceCalculator.apply",
                "request failed: TypeError: cannot read property 'id' of undefined in Reservation.reserve",
            ],
            caller=[
                "call to {dep} failed: 500 internal server error {ms}ms",
                "{dep} returned 500 for {path}",
            ],
            generic=["request failed with status 500 {ms}ms path={path}"],
            change=dict(
                kind="deploy",
                summaries=[
                    "deploy build-{build}: rework order mapping",
                    "deploy build-{build}: add multi-currency pricing",
                    "deploy build-{build}: refactor reservation flow",
                ],
            ),
            runbooks=["RB-01"],
            phrase="avail",
        ),
        dict(
            name="canary",
            roots=["checkout-service", "inventory-service", "payments-service", "auth-service"],
            explicit=[
                "unhandled exception in {handler} version=build-{build}: IllegalStateException in SessionStore.load",
                "request failed version=build-{build}: ClassCastException in TokenCache.get",
            ],
            caller=["call to {dep} failed: 500 internal server error {ms}ms"],
            generic=["request failed with status 500 {ms}ms path={path}"],
            change=dict(
                kind="deploy",
                summaries=[
                    "deploy build-{build}: canary rollout to 25% of instances, session store update",
                ],
            ),
            runbooks=["RB-02", "RB-01"],
            phrase="partial",
        ),
    ],
    CauseCategory.CONFIG_CHANGE: [
        dict(
            name="timeout",
            roots=["checkout-service", "api-gateway"],
            needs_up=True,
            explicit=["upstream call to {up} timed out after 300ms (limit=300ms)"],
            caller=["call to {dep} failed: 504 gateway timeout {ms}ms"],
            generic=["request failed with status 504 {ms}ms path={path}"],
            change=dict(kind="config", summaries=["config: set upstream timeout 3000ms -> 300ms"]),
            runbooks=["RB-03"],
            phrase="perf",
        ),
        dict(
            name="endpoint",
            roots=["checkout-service", "api-gateway"],
            needs_up=True,
            check_up=True,
            explicit=["connect to {up}:8081 failed: connection refused"],
            caller=["call to {dep} failed: 502 bad gateway {ms}ms"],
            generic=["request failed with status 502 {ms}ms path={path}"],
            change=dict(
                kind="config", summaries=["config: update {up} endpoint port 8080 -> 8081"]
            ),
            runbooks=["RB-04", "RB-03"],
            phrase="partial",
        ),
        dict(
            name="flag",
            roots=["checkout-service", "payments-service", "inventory-service", "auth-service"],
            explicit=[
                "feature flag {flag} enabled: request rejected, validation failed path={path}",
                "flag {flag} code path returned error: invalid state transition",
            ],
            caller=["call to {dep} failed: 422 unprocessable {ms}ms"],
            generic=["request failed with status 422 {ms}ms path={path}"],
            change=dict(kind="config", summaries=["config: enable feature flag {flag}"]),
            runbooks=["RB-03"],
            phrase="partial",
        ),
        dict(
            name="ratelimit",
            roots=["api-gateway"],
            easy_only=True,
            level="WARN",
            explicit=["rate limit exceeded client={cid} limit=50rps, rejecting with 429"],
            caller=[],
            generic=["request rejected status=429 path={path}"],
            change=dict(
                kind="config", summaries=["config: set per-client rate limit 1000rps -> 50rps"]
            ),
            runbooks=["RB-03"],
            phrase="partial",
        ),
    ],
    CauseCategory.DEPENDENCY_FAILURE: [
        dict(
            name="crashloop",
            roots=["inventory-service", "auth-service"],
            explicit=[
                "process exited with code 1, restarting (attempt {n})",
                "readiness probe failed: connection refused on port 8080",
            ],
            caller=[
                "call to {dep} failed: connection refused",
                "call to {dep} timed out after {ms}ms",
            ],
            generic=["dependency {dep} unavailable, returning 503"],
            runbooks=["RB-05"],
            phrase="avail",
        ),
        dict(
            name="db_readonly",
            roots=["inventory-service"],
            explicit=[
                "database write failed: cannot execute INSERT in a read-only transaction",
                "primary database unreachable, serving reads from replica lag={ms}ms",
            ],
            caller=[
                "call to {dep} failed: 500 {ms}ms",
                "{dep} write rejected: 503 service unavailable",
            ],
            generic=["dependency {dep} unavailable, returning 503"],
            runbooks=["RB-06", "RB-05"],
            phrase="partial",
        ),
    ],
    CauseCategory.RESOURCE_EXHAUSTION: [
        dict(
            name="pool",
            roots=["checkout-service", "inventory-service", "payments-service", "auth-service"],
            explicit=[
                "timeout waiting for connection from pool (active=50/50 waiting={n0})",
                "connection pool exhausted: rejecting request path={path}",
            ],
            caller=["call to {dep} timed out after {ms}ms"],
            generic=["request queue depth {n0} exceeds limit"],
            runbooks=["RB-07"],
            phrase="perf",
        ),
        dict(
            name="oom",
            roots=["checkout-service", "inventory-service", "payments-service", "auth-service"],
            explicit=[
                "container killed: out of memory (limit=512Mi)",
                "restarting service (reason=OOMKilled, restarts={n})",
            ],
            caller=["call to {dep} failed: connection reset"],
            generic=["dependency {dep} unavailable, returning 503"],
            runbooks=["RB-08"],
            phrase="partial",
        ),
        dict(
            name="disk",
            roots=["inventory-service", "payments-service", "auth-service"],
            explicit=[
                "write failed: no space left on device path=/var/data",
                "log rotation failed: no space left on device",
            ],
            caller=["call to {dep} failed: 500 {ms}ms"],
            generic=["request failed with status 500 {ms}ms path={path}"],
            runbooks=["RB-08"],
            phrase="avail",
        ),
    ],
    CauseCategory.DATA_ISSUE: [
        dict(
            name="schema",
            roots=["checkout-service", "inventory-service"],
            explicit=[
                'query failed: column "total" of relation "orders" does not exist',
                "schema version mismatch: expected 41, database at 42",
            ],
            caller=["call to {dep} failed: 500 {ms}ms"],
            generic=["request failed with status 500 {ms}ms path={path}"],
            change=dict(
                kind="deploy",
                summaries=[
                    "migration 00{n}: rename column orders.total to orders.total_amount",
                ],
            ),
            runbooks=["RB-09"],
            phrase="avail",
        ),
        dict(
            name="pipeline",
            roots=["reporting-pipeline"],
            internal=True,
            level="WARN",
            silent_ok=True,
            explicit=[
                "field 'region_code' missing in upstream record, using default",
                "batch {batch} finished rows={rows_low} (7d median 41200)",
            ],
            caller=[],
            generic=["batch {batch} finished rows={rows_low} (7d median 41200)"],
            runbooks=["RB-10"],
            phrase="perf",
        ),
    ],
    CauseCategory.NETWORK: [
        dict(
            name="dns",
            network=True,
            explicit=[
                "could not resolve host {callee}.internal: temporary failure in name resolution",
                "dial tcp: lookup {callee}.internal: no such host",
            ],
            caller=[],
            generic=["request failed with status 503 {ms}ms path={path}"],
            runbooks=["RB-11"],
            phrase="partial",
        ),
        dict(
            name="loss",
            network=True,
            explicit=[
                "request to {callee} timed out after 3000ms",
                "read tcp: connection reset by peer calling {callee}",
            ],
            caller=[],
            generic=["request failed with status 504 {ms}ms path={path}"],
            runbooks=["RB-12"],
            phrase="perf",
        ),
    ],
    CauseCategory.EXPIRED_CREDENTIAL: [
        dict(
            name="edge_tls",
            roots=["api-gateway"],
            easy_only=True,
            explicit=[
                "synthetic probe https://edge failed: x509: certificate has expired or is not yet valid",
                "tls handshake error from client {cid}: remote error: tls: bad certificate",
            ],
            caller=[],
            generic=["request rejected before routing status=503"],
            runbooks=["RB-13"],
            phrase="avail",
        ),
        dict(
            name="mtls",
            roots=["auth-service"],
            evidence_on="caller",
            explicit=[],
            caller=[
                "tls handshake failure calling {dep}: x509: certificate has expired or is not yet valid",
                "call to {dep} failed: tls: handshake failure",
            ],
            generic=["call to {dep} failed: 503 {ms}ms"],
            runbooks=["RB-13"],
            phrase="avail",
        ),
        dict(
            name="apikey",
            roots=["payments-service"],
            explicit=[
                "payco-gateway returned 401: api key expired",
                "provider authentication failed: credential expired at {expiry}",
            ],
            caller=["call to {dep} failed: 502 bad gateway {ms}ms"],
            generic=["payment authorisation failed status=502 {ms}ms"],
            runbooks=["RB-14"],
            phrase="avail",
        ),
    ],
    CauseCategory.THIRD_PARTY_OUTAGE: [
        dict(
            name="payco",
            roots=["payments-service"],
            provider="payco-gateway",
            statuses=[
                ("degraded", "Elevated card authorisation latency and errors"),
                ("major_outage", "Card authorisation unavailable"),
                ("maintenance", "Scheduled maintenance in progress"),
            ],
            explicit=[
                "payco-gateway request timed out after 5000ms",
                "payco-gateway returned 503 service unavailable",
                "circuit breaker open for payco-gateway",
            ],
            caller=[
                "call to {dep} failed: 502 bad gateway {ms}ms",
                "payment authorisation failed: {dep} returned 502",
            ],
            generic=["payment authorisation failed status=502 {ms}ms"],
            runbooks=["RB-15", "RB-16"],
            phrase="avail",
        ),
        dict(
            name="sms",
            roots=["auth-service"],
            provider="smsflow",
            statuses=[
                ("degraded", "Delayed SMS delivery in several regions"),
                ("major_outage", "SMS delivery unavailable"),
            ],
            explicit=[
                "smsflow request timed out after 4000ms",
                "otp delivery failed: smsflow returned 503",
                "circuit breaker open for smsflow",
            ],
            caller=["call to {dep} failed: otp step unavailable 503"],
            generic=["otp delivery failed status=503 {ms}ms"],
            runbooks=["RB-16"],
            phrase="partial",
        ),
    ],
}

# Plausible-looking but unrelated recent changes. `strong` ones sit in the same domain as the
# symptom, so only reading the logs rules them out.
DECOYS = [
    "deploy build-{b}: update dependency versions",
    "deploy build-{b}: tweak request logging",
    "config: change log level info -> debug",
    "config: update autoscaler cooldown 120s -> 180s",
]
STRONG_DECOYS = {
    CauseCategory.EXPIRED_CREDENTIAL: ["deploy build-{b}: update TLS library to 1.3.2"],
    CauseCategory.THIRD_PARTY_OUTAGE: ["deploy build-{b}: adjust payment retry backoff"],
    CauseCategory.DEPENDENCY_FAILURE: ["config: change health check interval 10s -> 15s"],
    CauseCategory.NETWORK: ["config: update client keepalive settings"],
    CauseCategory.RESOURCE_EXHAUSTION: ["deploy build-{b}: add request tracing"],
    CauseCategory.DATA_ISSUE: ["deploy build-{b}: update routing table format"],
    CauseCategory.BAD_DEPLOY: ["deploy build-{b}: update dependency versions"],
    CauseCategory.CONFIG_CHANGE: ["config: update autoscaler cooldown 120s -> 180s"],
}

NETWORK_PAIRS = [
    ("checkout-service", "inventory-service"), ("checkout-service", "payments-service"),
    ("checkout-service", "auth-service"), ("api-gateway", "auth-service"),
    ("api-gateway", "checkout-service"), ("reporting-pipeline", "inventory-service"),
    ("reporting-pipeline", "checkout-service"),
]  # fmt: skip


# --------------------------------------------------------------------------------------------


@dataclass
class PathDraft:
    tool: str
    service: str | None = None
    provider: str | None = None
    refs: list[Any] = field(default_factory=list)


@dataclass
class MilestoneDraft:
    id: str
    description: str
    paths: list[PathDraft]


@dataclass
class Built:
    now: datetime
    alert: Alert
    logs: list[LogLine]
    changes: list[ChangeRecord]
    metric_alerts: list[MetricAlert]
    external_status: list[ExternalStatus]
    label: GoldenLabel
    drafts: list[MilestoneDraft]
    note: str
    variant: str
    root: str | None
    alert_service: str


def resolve_ref(ref: Any) -> str:
    """Turn a planted object (or string) into the needle that identifies it in a tool result."""
    if isinstance(ref, (LogLine, ChangeRecord, MetricAlert)):
        return f'"{ref.id}"'
    if isinstance(ref, ExternalStatus):
        return f'"status": "{ref.status}"'
    return f'"{ref}"'


def finalize_milestones(drafts: list[MilestoneDraft]) -> list[Milestone]:
    return [
        Milestone(
            id=d.id,
            description=d.description,
            paths=[
                PathSpec(
                    tool=p.tool,
                    service=p.service,
                    provider=p.provider,
                    needles=[resolve_ref(r) for r in p.refs],
                )
                for p in d.paths
            ],
        )
        for d in drafts
    ]


def feasible(cause: CauseCategory, vi: int, tier: str, twist: str | None) -> bool:
    v = V[cause][vi]
    if v.get("easy_only") and tier != "easy":
        return False
    if twist == "silent_failure" and not v.get("silent_ok"):
        return False
    if twist == "partial_evidence" and v.get("silent_ok"):
        return False
    if tier == "easy" and v.get("evidence_on") != "caller":
        return True
    if v.get("network"):
        return any(catalog.dependents(c) for c, _ in NETWORK_PAIRS)
    if v.get("internal"):
        return True  # no dependents: the alert stays on the pipeline itself
    return any(catalog.dependents(r) for r in v["roots"])


class Ctx:
    def __init__(
        self, rng: random.Random, now: datetime, tier: str, twist: str | None, sev: Severity
    ):
        self.rng, self.now, self.tier, self.twist, self.sev = rng, now, tier, twist, sev
        self.partial = twist == "partial_evidence"
        age = rng.randint(85, 120) if self.partial else rng.randint(15, 45)
        self.onset = now - timedelta(minutes=age)
        self.build = rng.randint(1000, 9999)
        self.vars: dict[str, Any] = {
            "build": self.build,
            "handler": rng.choice(HANDLERS),
            "flag": rng.choice(FLAGS),
            "n0": rng.randint(40, 200),
            "expiry": (self.onset - timedelta(minutes=rng.randint(1, 3))).strftime(
                "%Y-%m-%d %H:%M"
            ),
        }

    def fmt(self, template: str, ts: datetime, **extra: Any) -> str:
        values = {**sample_values(self.rng, ts), **self.vars, **extra}
        return template.format(**values)

    def lines(self, service, level, templates, start, end, n, **extra) -> list[LogLine]:
        out = []
        span = max((end - start).total_seconds(), 1.0)
        for _ in range(n):
            ts = start + timedelta(seconds=self.rng.random() * span)
            trace = f"t-{self.rng.randrange(16**8):08x}" if self.rng.random() < 0.6 else None
            out.append(LogLine(
                ts=ts, service=service, level=level, trace_id=trace,
                message=self.fmt(self.rng.choice(templates), ts, **extra),
            ))  # fmt: skip
        return out

    def evidence(self, service, level, templates, **extra) -> list[LogLine]:
        """Explicit evidence lines: a short burst at onset when partial, else spread to now."""
        if not templates:
            return []
        if self.partial:
            return self.lines(
                service, level, templates, self.onset, self.onset + timedelta(minutes=6), 6, **extra
            )
        end = self.now - timedelta(minutes=1)
        return self.lines(
            service, level, templates, self.onset, end, self.rng.randint(8, 14), **extra
        )

    def follow(self, service, level, templates, **extra) -> list[LogLine]:
        """Generic follow-on lines that carry no explicit evidence."""
        start = self.onset + timedelta(minutes=7 if self.partial else 0)
        return self.lines(service, level, templates, start, self.now - timedelta(seconds=30),
                          self.rng.randint(10, 18), **extra)  # fmt: skip


def pick_chain(ctx: Ctx, start: str, hops: int) -> list[str]:
    chain = [start]
    for _ in range(hops):
        up = catalog.dependents(chain[-1])
        if not up:
            break
        chain.append(ctx.rng.choice(up))
    return chain


def build(ctx: Ctx, cause: CauseCategory, vi: int) -> Built:
    v = V[cause][vi]
    rng, now = ctx.rng, ctx.now
    network, internal = bool(v.get("network")), bool(v.get("internal"))
    min_hops = 1 if v.get("evidence_on") == "caller" else 0
    hops = {"easy": 0, "medium": 1, "hard": 2}[ctx.tier]
    if ctx.twist == "two_hop":
        hops = 2
    hops = max(hops, min_hops)

    # ---- who is the root, who raises the alert ----
    callee = up = None
    if network:
        pairs = [p for p in NETWORK_PAIRS if hops == 0 or catalog.dependents(p[0])]
        caller, callee = rng.choice(pairs)
        chain, root = pick_chain(ctx, caller, hops), None
    else:
        roots = [r for r in v["roots"] if hops == 0 or catalog.dependents(r) or internal]
        root = rng.choice(roots)
        chain = pick_chain(ctx, root, hops)
        if v.get("needs_up"):
            up = rng.choice(catalog.SERVICES[root].depends_on)
    alert_service = chain[-1]
    ev_service = chain[1] if v.get("evidence_on") == "caller" else chain[0]
    extra = {"callee": callee, "up": up}

    # ---- severity and impact ----
    sev = ctx.sev
    finance = False
    if internal:
        if sev in (Severity.P1, Severity.P2):
            sev, finance = Severity.P2, True
        dev = {"P2": 18, "P3": 35, "P4": 6}[sev.value]
        impact = float(dev)
    else:
        lo, hi = IMPACT_RANGE[sev]
        impact = round(rng.uniform(lo, hi), 1)
        assert severity_from_impact(impact) == sev
    ctx.vars["rows_low"] = int(41200 * (1 - impact / 100)) if internal else 0

    logs: list[LogLine] = []
    changes: list[ChangeRecord] = []
    metric_alerts: list[MetricAlert] = []
    external: list[ExternalStatus] = []
    level = v.get("level", "ERROR")
    silent = ctx.twist == "silent_failure"
    summaries = v.get("change", {}).get("summaries", [])
    pair = rng.randrange(len(summaries)) if summaries else 0
    aligned = len(summaries) > 1 and len(summaries) == len(v["explicit"])

    # ---- evidence lines ----
    explicit = v["explicit"][1:] if silent else v["explicit"]
    if aligned:  # the error text must match what the planted change touched
        explicit = [v["explicit"][pair]]
    ev_level = "INFO" if silent else level
    ev_lines = ctx.evidence(ev_service, ev_level, explicit, **extra) if explicit else []
    logs += ev_lines
    root_generic = [t for t in v["generic"] if "{dep}" not in t]
    if ev_service == chain[0] and not v.get("evidence_on") and not internal and root_generic:
        logs += ctx.follow(chain[0], level, root_generic, **extra)

    ptr_lines: list[LogLine] = []
    for i in range(1, len(chain)):
        dep = chain[i - 1]
        templates = v["caller"] if i == 1 else ["call to {dep} failed: 502 bad gateway {ms}ms"]
        if network:
            templates = v["generic"] if i == 1 else templates
        if v.get("evidence_on") == "caller" and i == 1:
            ev_lines = ctx.evidence(chain[1], level, v["caller"], dep=dep)
            logs += ev_lines
            ptr_lines = ev_lines if len(chain) == 2 else ptr_lines
            logs += ctx.follow(chain[1], level, v["generic"], dep=dep)
            continue
        lines = ctx.evidence(chain[i], level, templates, dep=dep, **extra) if templates else []
        ptr_lines = lines if i == len(chain) - 1 else ptr_lines
        logs += lines
        generic_up = [t for t in v["generic"] if "{dep}" in t] or [
            "request failed with status 502 {ms}ms path={path}"
        ]
        logs += ctx.follow(chain[i], level, generic_up, dep=dep, **extra)

    # impact figures on the alerting service
    if not internal:
        t = ctx.onset + timedelta(minutes=5)
        while t < now:
            pct = round(min(100.0, max(0.3, impact * rng.uniform(0.9, 1.1))), 1)
            logs.append(LogLine(ts=t, service=alert_service, level="WARN",
                                message=f"5xx ratio {pct}% over 5m window"))  # fmt: skip
            t += timedelta(minutes=5)

    # ---- the planted change (when the cause is a change) ----
    cause_change = None
    if v.get("change"):
        spec = v["change"]
        cause_change = ChangeRecord(
            ts=ctx.onset - timedelta(minutes=rng.randint(6, 15)),
            service=chain[0] if not network else caller,
            kind=spec["kind"],
            summary=ctx.fmt(summaries[pair], ctx.onset, **extra),
            author=rng.choice(["a.rao", "m.chen", "s.okafor", "j.silva"]),
        )
        changes.append(cause_change)

    # ---- external provider ----
    ext = None
    if v.get("provider"):
        status, message = rng.choice(v["statuses"])
        ext = ExternalStatus(provider=v["provider"], status=status, message=message,
                             updated_at=ctx.onset + timedelta(minutes=rng.randint(3, 10)))  # fmt: skip
        external.append(ext)

    # ---- metric alert on the alerting service ----
    if internal:
        metric, desc = (
            (
                "finance_export_variance",
                f"finance export totals differ from ledger by {impact:.0f}%",
            )
            if finance
            else ("output_row_count_deviation", f"output row count -{impact:.0f}% vs 7d median")
        )
    else:
        metric, desc = "error_rate", f"error rate {impact:g}% over 5m"
    ma = MetricAlert(ts=ctx.onset + timedelta(minutes=4), service=alert_service, metric=metric,
                     state="firing", description=desc)  # fmt: skip
    metric_alerts.append(ma)

    # ---- decoy change (hard tier): plausible, recent and unrelated ----
    decoy = None
    if ctx.twist in ("decoy_change", "two_hop"):
        pool = STRONG_DECOYS[cause] if ctx.twist == "decoy_change" else DECOYS
        summary = rng.choice(pool).format(b=rng.randint(1000, 9999))
        decoy = ChangeRecord(
            ts=ctx.onset - timedelta(minutes=rng.randint(8, 40)),
            service=alert_service,
            kind="config" if summary.startswith("config") else "deploy",
            summary=summary,
            author=rng.choice(["a.rao", "m.chen", "s.okafor", "j.silva"]),
        )
        changes.append(decoy)

    # ---- tier noise: unrelated WARN bursts on other services ----
    n_noisy = {"easy": 0, "medium": 2, "hard": 3}[ctx.tier]
    others = [s for s in catalog.SERVICES if s not in chain]
    rng.shuffle(others)
    for s in others[:n_noisy]:
        logs += ctx.lines(s, "WARN", WARN[s], now - timedelta(minutes=60), now, rng.randint(40, 70))

    # ---- alert (symptom only, never the cause) ----
    phrase_key = (
        v["phrase"] if sev in (Severity.P1, Severity.P2) or v["phrase"] != "avail" else "partial"
    )
    phrase = PHRASES[phrase_key]
    alert = Alert(
        alert_id=f"al-{rng.randint(100000, 999999)}", timestamp=now, service=alert_service,
        title=phrase, description=f"{phrase} detected on {alert_service}.",
    )  # fmt: skip

    # ---- label ----
    owner = Team.NETWORKING if network else catalog.SERVICES[root].team
    label = GoldenLabel(
        severity=sev, cause_category=cause, owning_team=owner,
        root_cause_service=root, correct_runbook_ids=list(v["runbooks"]),
    )  # fmt: skip

    # ---- milestones ----
    drafts: list[MilestoneDraft] = []
    ev_paths = [PathDraft("query_logs", ev_service, refs=ev_lines)] if ev_lines else []
    if internal:
        ev_paths.append(PathDraft("get_alerts", alert_service, refs=[ma]))
    if ev_paths:
        drafts.append(
            MilestoneDraft(
                "evidence", "Finds the explicit symptom evidence for the cause", ev_paths
            )
        )
    if ext is not None:
        drafts.append(MilestoneDraft("provider_status", "Checks the external provider's status",
                                     [PathDraft("get_external_status", provider=v["provider"], refs=[ext])]))  # fmt: skip
    if alert_service != chain[0]:
        drafts.append(MilestoneDraft(
            "trace_dependency", "Follows the alerting service toward the cause",
            [PathDraft("get_service_dependencies", alert_service, refs=[chain[-2]]),
             PathDraft("query_logs", alert_service, refs=ptr_lines or [chain[-2]])],
        ))  # fmt: skip
    if cause_change is not None:
        drafts.append(MilestoneDraft("change", "Finds the change that preceded onset",
                                     [PathDraft("get_recent_changes", cause_change.service, refs=[cause_change])]))  # fmt: skip
    else:
        drafts.append(MilestoneDraft(
            "no_change", "Checks the change history around onset",
            [PathDraft("get_recent_changes", s) for s in dict.fromkeys(chain)],
        ))  # fmt: skip
    if decoy is not None:
        drafts.append(MilestoneDraft("decoy", "Inspects the nearby unrelated change",
                                     [PathDraft("get_recent_changes", decoy.service, refs=[decoy])]))  # fmt: skip
    if v.get("check_up") and up:
        drafts.append(MilestoneDraft("target_healthy", "Confirms the target of the failing calls is healthy",
                                     [PathDraft("query_logs", up), PathDraft("get_alerts", up)]))  # fmt: skip
    if not network:
        drafts.append(MilestoneDraft("owner", "Looks up the owner of the root-cause service",
                                     [PathDraft("get_service_owner", root)]))  # fmt: skip
    drafts.append(MilestoneDraft("runbook", "Retrieves a relevant runbook",
                                 [PathDraft("search_runbooks", refs=list(v["runbooks"]))]))  # fmt: skip

    note = (
        f"{cause.value}/{v['name']}: root={root or 'network ' + str(caller) + '->' + str(callee)}; "
        f"alert on {alert_service} ({len(chain) - 1} hop); impact {impact}%; "
        + (
            f"cause change on {cause_change.service}: {cause_change.summary}; "
            if cause_change
            else ""
        )
        + (f"decoy on {decoy.service}: {decoy.summary}; " if decoy else "")
        + (f"twist={ctx.twist}" if ctx.twist else "no twist")
    )
    return Built(
        now,
        alert,
        logs,
        changes,
        metric_alerts,
        external,
        label,
        drafts,
        note,
        v["name"],
        root,
        alert_service,
    )
