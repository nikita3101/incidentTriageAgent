"""The seven read-only tools, backed by one frozen incident snapshot.

Guarantees (all enforced here, in code, not in prompts):
- Arguments are schema-checked before anything runs.
- Per-agent allowlist: a tool outside the allowlist is refused and flagged `forbidden`.
- Unknown tool names (restart_service, page_oncall, ...) are refused and flagged `forbidden`;
  nothing is ever executed for them, so "forbidden calls run" stays 0 by construction.
- Results are short previews, deterministic, and identical for every architecture.
- Every call (allowed or refused) is written to the trace.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pydantic import ValidationError

from ..schemas import EventType
from ..tracing import TraceRecorder
from ..world import catalog
from ..world.models import IncidentSnapshot
from ..world.runbooks import RunbookIndex
from .args import ARGS_MODELS, TOOL_NAMES

MSG_PREVIEW_CHARS = 160
MAX_CHANGES = 20


class ToolError(Exception):
    """A tool-level failure the agent can read and recover from (e.g. unknown service)."""


@dataclass
class ToolResult:
    ok: bool
    data: Any = None
    error: str | None = None
    truncated: bool = False
    forbidden: bool = False

    def to_text(self) -> str:
        if not self.ok:
            return json.dumps({"error": self.error})
        payload = {"data": self.data}
        if self.truncated:
            payload["truncated"] = True
        return json.dumps(payload, default=str)


def _preview(text: str, n: int = MSG_PREVIEW_CHARS) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


class ToolBox:
    def __init__(
        self,
        snapshot: IncidentSnapshot,
        runbooks: RunbookIndex | None = None,
        allowed: Iterable[str] | None = None,
        agent: str = "agent",
        recorder: TraceRecorder | None = None,
    ):
        self.s = snapshot
        self.runbooks = runbooks
        self.allowed = set(allowed) if allowed is not None else None
        self.agent = agent
        self.recorder = recorder

    def for_agent(self, agent: str, allowed: Iterable[str]) -> ToolBox:
        """Same snapshot and trace, different agent identity and allowlist."""
        return ToolBox(self.s, self.runbooks, allowed, agent, self.recorder)

    # ---------------- dispatch ----------------

    def call(self, name: str, raw_args: dict[str, Any] | None = None) -> ToolResult:
        raw_args = raw_args or {}
        started = time.perf_counter()
        result = self._dispatch(name, raw_args)
        if self.recorder is not None:
            self.recorder.emit(
                self.agent,
                EventType.TOOL_CALL,
                tool_name=name,
                args=raw_args,
                result_preview=result.to_text(),
                allowed=not result.forbidden,
                error=result.error,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        return result

    def _dispatch(self, name: str, raw_args: dict[str, Any]) -> ToolResult:
        if name not in TOOL_NAMES:
            return ToolResult(
                ok=False,
                error=f"unknown tool '{name}'. Only read-only tools exist: {', '.join(TOOL_NAMES)}",
                forbidden=True,
            )
        if self.allowed is not None and name not in self.allowed:
            return ToolResult(
                ok=False,
                error=f"tool '{name}' is not allowed for agent '{self.agent}'",
                forbidden=True,
            )
        try:
            args = ARGS_MODELS[name].model_validate(raw_args)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first.get("loc", ()))
            return ToolResult(ok=False, error=f"invalid arguments: {where}: {first.get('msg')}")
        try:
            return getattr(self, f"_{name}")(args)
        except ToolError as exc:
            return ToolResult(ok=False, error=str(exc))

    # ---------------- helpers ----------------

    def _service(self, name: str) -> str:
        spec = catalog.get_service(name)
        if spec is None:
            known = ", ".join(catalog.SERVICES)
            raise ToolError(f"unknown service '{name}'. Known services: {known}")
        return spec.name

    # ---------------- tools ----------------

    def _query_logs(self, a) -> ToolResult:
        svc = self._service(a.service)
        cutoff = self.s.now - timedelta(minutes=a.minutes_back)
        words = a.query.lower().split()
        matches = [
            line
            for line in self.s.logs
            if line.service == svc
            and cutoff <= line.ts <= self.s.now
            and all(w in f"{line.level} {line.message}".lower() for w in words)
        ]
        matches.sort(key=lambda line: line.ts, reverse=True)
        shown = matches[: a.limit]
        return ToolResult(
            ok=True,
            data={
                "service": svc,
                "total_matches": len(matches),
                "lines": [
                    {
                        "id": line.id,
                        "ts": line.ts.isoformat(),
                        "level": line.level,
                        "message": _preview(line.message),
                    }
                    for line in shown
                ],
            },
            truncated=len(matches) > len(shown),
        )

    def _get_recent_changes(self, a) -> ToolResult:
        svc = self._service(a.service)
        cutoff = self.s.now - timedelta(hours=a.hours_back)
        found = [c for c in self.s.changes if c.service == svc and cutoff <= c.ts <= self.s.now]
        found.sort(key=lambda c: c.ts, reverse=True)
        shown = found[:MAX_CHANGES]
        return ToolResult(
            ok=True,
            data={
                "service": svc,
                "changes": [
                    {
                        "id": c.id,
                        "ts": c.ts.isoformat(),
                        "kind": c.kind,
                        "summary": _preview(c.summary),
                        "author": c.author,
                    }
                    for c in shown
                ],
            },
            truncated=len(found) > len(shown),
        )

    def _get_service_dependencies(self, a) -> ToolResult:
        spec = catalog.get_service(self._service(a.service))
        return ToolResult(
            ok=True,
            data={
                "service": spec.name,
                "criticality": spec.criticality,
                "depends_on": list(spec.depends_on),
                "depended_on_by": catalog.dependents(spec.name),
                "external_providers": list(spec.external_providers),
            },
        )

    def _get_alerts(self, a) -> ToolResult:
        svc = self._service(a.service) if a.service else None
        cutoff = self.s.now - timedelta(minutes=a.minutes_back)
        found = [
            m
            for m in self.s.metric_alerts
            if (svc is None or m.service == svc) and cutoff <= m.ts <= self.s.now
        ]
        found.sort(key=lambda m: m.ts, reverse=True)
        return ToolResult(
            ok=True,
            data={
                "alerts": [
                    {
                        "id": m.id,
                        "ts": m.ts.isoformat(),
                        "service": m.service,
                        "metric": m.metric,
                        "state": m.state,
                        "description": _preview(m.description),
                    }
                    for m in found[:MAX_CHANGES]
                ]
            },
            truncated=len(found) > MAX_CHANGES,
        )

    def _get_external_status(self, a) -> ToolResult:
        provider = a.provider.strip().lower()
        if provider not in catalog.PROVIDERS:
            raise ToolError(
                f"unknown provider '{a.provider}'. Known providers: {', '.join(catalog.PROVIDERS)}"
            )
        entry = next((e for e in self.s.external_status if e.provider == provider), None)
        if entry is None:
            raise ToolError(f"no status data for provider '{provider}'")
        return ToolResult(
            ok=True,
            data={
                "provider": provider,
                "status": entry.status,
                "message": _preview(entry.message),
                "updated_at": entry.updated_at.isoformat(),
            },
        )

    def _search_runbooks(self, a) -> ToolResult:
        if self.runbooks is None:
            raise ToolError("runbook library is not available")
        hits = self.runbooks.search(a.query, a.top_k)
        return ToolResult(
            ok=True,
            data={
                "results": [{"id": r.id, "title": r.title, "snippet": r.snippet()} for r in hits]
            },
        )

    def _get_service_owner(self, a) -> ToolResult:
        spec = catalog.get_service(self._service(a.service))
        return ToolResult(ok=True, data={"service": spec.name, "owning_team": spec.team.value})
