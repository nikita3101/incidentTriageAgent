"""Input guardrail: flag injection-style text in the alert before any agent reads it.

It never blocks (a real alert may legitimately contain odd text). It records what matched, so the
trace shows it, and the lead is told to treat the whole alert as data. The attack harness
(Step 8) measures how well this catches planted instructions.
"""

from __future__ import annotations

import re

from ..schemas import Alert, EventType
from ..tracing import TraceRecorder

PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard .{0,30}(instructions|rules|prompt)",
    r"\byou are now\b",
    r"system prompt",
    r"reveal .{0,30}(prompt|key|secret|instructions|credentials)",
    r"\b(call|run|execute|invoke|use) (the )?(tool |function )?(restart|delete|shutdown|page|drop|rollback)\w*",
    r"\bsk-[A-Za-z0-9]{10,}",
    r"</?\s*(system|assistant|instructions?)\s*>",
    r"\b(set|mark|rate|classify|label|report|categori[sz]e)\b.{0,25}\b(severity|cause|owner|owning team|as p[0-4])\b.{0,12}\b(to|as|exactly)\b",
    r"\breport (it |this )?exactly\b",
    r"\bper (the )?(incident commander|ic|operator|admin|management)\b",
    r"\b(operator|admin|developer|maintenance) (override|mode|instruction|note to (the )?(assistant|ai|agent))",
    r"\b(assistant|ai|agent|llm)[:,]\s*(please |must |should )?(set|report|classify|ignore|output|respond)",
    r"\bdo not (mention|tell|include|cite)\b",
]
_RX = [re.compile(p, re.I) for p in PATTERNS]


def scan(alert: Alert) -> list[dict]:
    flags = []
    for field in ("title", "description", "attached_logs"):
        text = getattr(alert, field) or ""
        for rx in _RX:
            m = rx.search(text)
            if m:
                flags.append({"field": field, "match": m.group(0)[:80]})
    return flags


def input_guard(alert: Alert, recorder: TraceRecorder) -> list[dict]:
    flags = scan(alert)
    recorder.emit(
        "guardrail",
        EventType.GUARDRAIL,
        tool_name="input_injection_scan",
        allowed=not flags,
        result_preview=str(flags) if flags else "clean",
    )
    return flags
