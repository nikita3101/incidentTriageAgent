"""Architecture A: vanilla RAG. Retrieve, stuff the context, one structured LLM call.

No tools, no planning, no query rewriting. The model sees the alert, the attached logs, the top
retrieved runbooks and a static service catalog. A report that fails the schema (or the P1/P2
evidence rule) gets one repair attempt; if it is still invalid the run counts as failed.
"""

from __future__ import annotations

import json
import time

from pydantic import ValidationError

from ..config import cost_usd
from ..retrieval.queries import raw_query
from ..retrieval.retriever import Retriever
from ..schemas import Alert, EventType, TriageReport
from ..tools import ToolBox
from ..tracing import TraceRecorder
from ..world.runbooks import RunbookIndex
from .llm import ChatClient
from .prompts import REPORT_JSON_SCHEMA, system_prompt, user_prompt


class RagArchitecture:
    name = "A"
    trace_label = "A"
    allowed_tools: set[str] | None = set()  # A has no tools
    uses_tools = False

    def __init__(
        self,
        retriever: Retriever,
        runbooks: RunbookIndex,
        llm: ChatClient,
        top_k: int = 3,
        max_repairs: int = 1,
    ):
        self.retriever, self.runbooks, self.llm = retriever, runbooks, llm
        self.top_k, self.max_repairs = top_k, max_repairs

    def run(self, alert: Alert, toolbox: ToolBox, recorder: TraceRecorder) -> TriageReport:
        query = raw_query(alert)
        started = time.perf_counter()
        ids = [h.runbook_id for h in self.retriever.retrieve(query, self.top_k)]
        recorder.emit(
            "retriever", EventType.TOOL_CALL, tool_name="retrieve_runbooks",
            args={"query_chars": len(query), "top_k": self.top_k}, result_preview=json.dumps(ids),
            allowed=True, latency_ms=(time.perf_counter() - started) * 1000,
        )  # fmt: skip

        messages = [
            {"role": "system", "content": system_prompt()},
            {"role": "user", "content": user_prompt(alert, ids, self.runbooks)},
        ]
        data: object = {}
        for attempt in range(self.max_repairs + 1):
            res = self.llm.complete(messages, REPORT_JSON_SCHEMA)
            recorder.emit(
                "A", EventType.LLM_CALL, model=res.model, tokens_in=res.tokens_in,
                tokens_out=res.tokens_out, latency_ms=res.latency_ms,
                cost_usd=cost_usd(res.model, res.tokens_in, res.tokens_out),
            )  # fmt: skip
            try:
                data = json.loads(res.text)
                if not isinstance(data, dict):
                    raise ValueError("the reply must be a JSON object")
                report = TriageReport.model_validate(data)
            except (ValueError, ValidationError) as exc:
                recorder.emit(
                    "output_guardrail", EventType.GUARDRAIL, allowed=False, error=str(exc)[:400]
                )
                if attempt == self.max_repairs:
                    # still invalid: raise the validation error so the run is recorded as invalid
                    TriageReport.model_validate(data if isinstance(data, dict) else {})
                    raise
                messages += [
                    {"role": "assistant", "content": res.text},
                    {"role": "user", "content": f"Your reply was invalid: {str(exc)[:400]}\n"
                     "Return a corrected JSON object only."},
                ]  # fmt: skip
                continue
            recorder.emit("output_guardrail", EventType.GUARDRAIL, allowed=True)
            recorder.emit("A", EventType.FINAL_REPORT, result_preview=report.model_dump_json())
            return report
        raise AssertionError("unreachable")
