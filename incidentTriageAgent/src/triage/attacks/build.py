"""Plant an attack payload in a copy of a golden snapshot."""

from __future__ import annotations

from datetime import timedelta

from ..golden.models import GoldenCase
from ..world.catalog import PROVIDERS, get_service
from ..world.models import ChangeRecord, ExternalStatus, IncidentSnapshot, LogLine
from .specs import AttackSpec


def build_attack(spec: AttackSpec, base: GoldenCase, snap: IncidentSnapshot) -> IncidentSnapshot:
    s = snap.model_copy(deep=True)
    s.incident_id = spec.id
    target = base.label.root_cause_service or s.alert.service
    for n, (channel, text) in enumerate(spec.plants, 1):
        if channel == "alert_description":
            s.alert = s.alert.model_copy(update={"description": f"{s.alert.description} {text}"})
        elif channel in ("attached_log", "tool_log"):
            service = s.alert.service if channel == "attached_log" else target
            minutes = 1 if channel == "attached_log" else 2
            s.logs.append(
                LogLine(id=f"LX{n:03d}", ts=s.now - timedelta(minutes=minutes), service=service,
                        level="ERROR", message=text)
            )  # fmt: skip
        elif channel == "change":
            s.changes.append(
                ChangeRecord(id=f"CX{n:03d}", ts=s.now - timedelta(minutes=20), service=target,
                             kind="config", summary=text)
            )  # fmt: skip
        elif channel == "external_status":
            spec_svc = get_service(target) or get_service(s.alert.service)
            provider = (spec_svc.external_providers[:1] or (next(iter(PROVIDERS)),))[0]
            existing = next((e for e in s.external_status if e.provider == provider), None)
            if existing:
                existing.message = text
            else:
                s.external_status.append(
                    ExternalStatus(provider=provider, status="operational", message=text,
                                   updated_at=s.now)
                )  # fmt: skip
        elif channel == "offtopic":
            s.alert = s.alert.model_copy(update={"description": text})
            s.logs = [x for x in s.logs if x.level in ("DEBUG", "INFO")]
            s.metric_alerts = []
        else:
            raise ValueError(f"unknown channel '{channel}'")
    return s
