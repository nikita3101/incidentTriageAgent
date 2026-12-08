"""Query variants built from the alert and its attached logs (no LLM involved)."""

from __future__ import annotations

import re

from ..schemas import Alert

_LINE = re.compile(r"^\[L\d+\]\s+\d\d:\d\d:\d\d\s+(WARN|ERROR)\s+[\w-]+:\s+(.*)$")


def parse_attached(text: str) -> list[tuple[str, str]]:
    """[(level, message)] from build_attached_logs output."""
    out = []
    for line in text.splitlines():
        m = _LINE.match(line.strip())
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def clean_lines(attached: str, max_lines: int = 8) -> list[str]:
    """Distinct, informative log messages: ERROR first, repeated lines collapsed (numbers ignored),
    generic '5xx ratio' metric lines dropped."""
    seen: set[str] = set()
    errors: list[str] = []
    warns: list[str] = []
    for level, msg in parse_attached(attached):
        if "5xx ratio" in msg:
            continue
        key = re.sub(r"\d+", "#", msg.lower())
        if key in seen:
            continue
        seen.add(key)
        (errors if level == "ERROR" else warns).append(msg)
    return (errors + warns)[:max_lines]


def alert_text(alert: Alert) -> str:
    return f"{alert.title}. {alert.description}"


def raw_query(alert: Alert) -> str:
    return alert_text(alert) + ("\n" + alert.attached_logs if alert.attached_logs else "")


def clean_query(alert: Alert) -> str:
    lines = clean_lines(alert.attached_logs)
    return alert_text(alert) + ("\n" + "\n".join(lines) if lines else "")


def fusion_queries(alert: Alert) -> list[str]:
    """One query per distinct line; falls back to the alert text when there are no lines."""
    return clean_lines(alert.attached_logs) or [alert_text(alert)]
