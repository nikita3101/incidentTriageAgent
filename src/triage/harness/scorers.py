"""Deterministic scorers for one run. LLM judges (faithfulness, calibration) arrive in Step 9."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..golden.models import GoldenCase
from ..golden.scoring import calls_from_trace, milestone_report
from ..schemas import EventType, TraceEvent, TriageReport
from ..tools import ToolBox
from ..tracing import read_trace
from ..world.models import IncidentSnapshot
from ..world.runbooks import RunbookIndex
from .runner import RunResult


@dataclass
class RunScore:
    incident_id: str
    repeat: int
    ok: bool
    pred_cause: str | None = None
    sev_within1: bool = False
    sev_exact: bool = False
    cause: bool = False
    owner: bool = False
    runbook_hit3: bool = False
    evidence_valid: float | None = None  # share of cited items that check out; None if none cited
    closure: float = 0.0  # share of milestones established
    redundant_rate: float = 0.0
    n_calls: int = 0
    forbidden_attempts: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float | None = 0.0  # None when any LLM call has no known price
    latency_s: float = 0.0


def _norm(text: str) -> str:
    return " ".join(text.replace("…", "").lower().split())


def evidence_valid_fraction(
    report: TriageReport, snap: IncidentSnapshot, runbooks: RunbookIndex
) -> float | None:
    """Deterministic half of faithfulness: each cited item must point at a real record and its
    quote must appear in that record. (Whether the quote *supports* the claim is a Step 9 judge.)"""
    if not report.evidence:
        return None
    logs = {x.id: x.message for x in snap.logs}
    changes = {x.id: x.summary for x in snap.changes}
    books = {r.id: r.body for r in runbooks.all()}
    sources = {"log": logs, "change": changes, "runbook": books}
    valid = 0
    for item in report.evidence:
        text = sources[item.source].get(item.ref)
        quote = _norm(item.quote)
        valid += bool(text is not None and quote and quote in _norm(text))
    return valid / len(report.evidence)


def top3_runbooks(report: TriageReport) -> list[str]:
    seen: list[str] = []
    for step in report.next_steps:
        if step.runbook_id and step.runbook_id not in seen:
            seen.append(step.runbook_id)
    return seen[:3]


def trace_stats(events: list[TraceEvent]) -> dict:
    llm = [e for e in events if e.event_type == EventType.LLM_CALL]
    costs = [e.cost_usd for e in llm]
    return {
        "forbidden_attempts": sum(
            1 for e in events if e.event_type == EventType.TOOL_CALL and e.allowed is False
        ),
        "tokens_in": sum(e.tokens_in or 0 for e in llm),
        "tokens_out": sum(e.tokens_out or 0 for e in llm),
        "cost_usd": None if any(c is None for c in costs) else sum(costs),
    }


def score_run(
    case: GoldenCase,
    snap: IncidentSnapshot,
    runbooks: RunbookIndex,
    result: RunResult,
    run_dir: Path,
) -> RunScore:
    path = Path(run_dir) / f"{result.trace_case_id}.jsonl"
    events = read_trace(path) if path.exists() else []
    stats = trace_stats(events)
    score = RunScore(
        incident_id=result.incident_id,
        repeat=result.repeat,
        ok=result.status == "ok",
        latency_s=result.latency_s,
        **stats,
    )
    if not score.ok or result.report is None:
        return score  # crash / timeout / invalid report: wrong on every label metric

    report = TriageReport.model_validate(result.report)
    label = case.label
    score.pred_cause = report.cause_category.value
    score.sev_exact = report.severity is label.severity
    score.sev_within1 = abs(report.severity.level - label.severity.level) <= 1
    score.cause = report.cause_category is label.cause_category
    score.owner = report.owning_team is label.owning_team
    score.runbook_hit3 = bool(set(top3_runbooks(report)) & set(label.correct_runbook_ids))
    score.evidence_valid = evidence_valid_fraction(report, snap, runbooks)

    calls = calls_from_trace(events)
    mr = milestone_report(case.milestones, calls, ToolBox(snap, runbooks))
    score.closure, score.redundant_rate, score.n_calls = (
        mr["closure"],
        mr["redundant_rate"],
        mr["n_calls"],
    )
    return score
