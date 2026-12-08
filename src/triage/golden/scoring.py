"""Milestone scoring by replay.

Tools are deterministic over a frozen snapshot, so a milestone is checked by replaying each traced
call against the snapshot and looking for the milestone's needles in the *full* result.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..schemas import EventType, TraceEvent
from ..tools import ToolBox
from .models import Milestone, PathSpec


def _norm(value: Any) -> str | None:
    return value.strip().lower() if isinstance(value, str) else None


def call_matches(path: PathSpec, name: str, args: dict[str, Any]) -> bool:
    if name != path.tool:
        return False
    if path.service is not None and _norm(args.get("service")) != path.service:
        return False
    if path.provider is not None and _norm(args.get("provider")) != path.provider:
        return False
    return True


def calls_from_trace(events: Iterable[TraceEvent]) -> list[tuple[str, dict[str, Any]]]:
    """Executed tool calls only; refused (forbidden) calls never count toward milestones."""
    return [
        (e.tool_name, e.args or {})
        for e in events
        if e.event_type == EventType.TOOL_CALL and e.tool_name and e.allowed is not False
    ]


def milestone_satisfied(
    milestone: Milestone, calls: Iterable[tuple[str, dict[str, Any]]], toolbox: ToolBox
) -> bool:
    for name, args in calls:
        for path in milestone.paths:
            if not call_matches(path, name, args):
                continue
            result = toolbox.call(name, args)
            if not result.ok:
                continue
            if not path.needles or any(n in result.to_text() for n in path.needles):
                return True
    return False


def milestone_report(
    milestones: list[Milestone],
    calls: list[tuple[str, dict[str, Any]]],
    toolbox: ToolBox,
) -> dict[str, Any]:
    """Per-milestone status plus evidence-closure rate and redundant-call rate."""
    status = {m.id: milestone_satisfied(m, calls, toolbox) for m in milestones}
    seen, redundant = set(), 0
    for name, args in calls:
        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        redundant += key in seen
        seen.add(key)
    return {
        "milestones": status,
        "closure": sum(status.values()) / len(status) if status else 1.0,
        "n_calls": len(calls),
        "redundant_rate": redundant / len(calls) if calls else 0.0,
    }
