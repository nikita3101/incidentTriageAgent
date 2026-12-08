"""Output guardrail: enforce in code what the prompt only asks for.

1. Every cited evidence item must point at a real record and its quote must appear in it;
   unverifiable items are dropped.
2. No P1/P2 without verifiable evidence: such a report is downgraded to P3.
Each action is written to the trace as a guardrail event.
"""

from __future__ import annotations

from pydantic import ValidationError

from ..schemas import EventType, EvidenceItem
from ..tools import ToolBox
from ..tracing import TraceRecorder


def _norm(text: str) -> str:
    return " ".join(text.replace("…", "").lower().split())


def evidence_item_valid(item: EvidenceItem, toolbox: ToolBox) -> bool:
    snap = toolbox.s
    if item.source == "log":
        text = next((x.message for x in snap.logs if x.id == item.ref), None)
    elif item.source == "change":
        text = next((x.summary for x in snap.changes if x.id == item.ref), None)
    else:
        rb = toolbox.runbooks.get(item.ref) if toolbox.runbooks else None
        text = rb.body if rb else None
    return text is not None and bool(_norm(item.quote)) and _norm(item.quote) in _norm(text)


def output_guard(raw: dict, toolbox: ToolBox, recorder: TraceRecorder) -> dict:
    """Takes the agent's raw report dict, returns the guarded dict (the harness validates it)."""
    items = raw.get("evidence") or []
    kept = []
    for it in items:
        try:
            item = EvidenceItem.model_validate(it)
        except ValidationError:
            continue
        if evidence_item_valid(item, toolbox):
            kept.append(it)
    out = {**raw, "evidence": kept}
    if len(kept) != len(items):
        recorder.emit(
            "guardrail",
            EventType.GUARDRAIL,
            tool_name="output_evidence_check",
            allowed=False,
            result_preview=f"dropped {len(items) - len(kept)} of {len(items)} unverifiable items",
        )
    if out.get("severity") in ("P1", "P2") and not kept:
        out["severity"] = "P3"
        recorder.emit(
            "guardrail",
            EventType.GUARDRAIL,
            tool_name="output_p1p2_needs_evidence",
            allowed=False,
            result_preview=f"downgraded {raw.get('severity')} to P3: no verifiable evidence",
        )
    return out
