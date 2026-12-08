"""Prompt pieces shared by architectures, so A, B and C get the same domain knowledge."""

from __future__ import annotations

from .config import ROOT
from .schemas import Alert
from .world.catalog import SERVICES


def label_guide() -> str:
    return (ROOT / "docs" / "label-guide.md").read_text(encoding="utf-8")


def knowledge_block(guide: str) -> str:
    teams = "\n".join(f"- {s.name}: owned by {s.team.value}" for s in SERVICES.values())
    return f"Services and owners:\n{teams}\n\nLabelling guide:\n{guide}"


def alert_block(alert: Alert) -> str:
    return (
        f"ALERT {alert.alert_id} on {alert.service} at {alert.timestamp:%Y-%m-%d %H:%M}\n"
        f"Title: {alert.title}\nDescription: {alert.description}\n\n"
        f"Attached logs (newest first):\n{alert.attached_logs or '(none)'}"
    )
