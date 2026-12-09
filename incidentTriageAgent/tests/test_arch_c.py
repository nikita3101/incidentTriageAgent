from types import SimpleNamespace

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import AIMessage  # noqa: E402

from triage.architectures.c_multi import MultiAgentArchitecture  # noqa: E402
from triage.harness.runner import run_architecture  # noqa: E402
from triage.world.runbooks import RunbookIndex  # noqa: E402

RB = RunbookIndex.load()


def msg(name, args, i):
    m = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"c{i}"}])
    m.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    return m


class ScriptedLLM:
    def __init__(self, script):
        self.script, self.i = script, 0

    def bind_tools(self, specs, tool_choice=None):
        return SimpleNamespace(invoke=self._invoke)

    def _invoke(self, messages):
        out = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return out


REPORT = {
    "severity": "P1", "cause_category": "bad_deploy", "owning_team": "payments",
    "evidence": [{"source": "log", "ref": "L99999", "quote": "invented"}],
    "next_steps": [], "confidence": 0.9,
}  # fmt: skip


def _run(tmp_path, snapshot, lead, worker):
    arch = MultiAgentArchitecture(lead_llm=ScriptedLLM(lead), worker_llm=ScriptedLLM(worker))
    case = SimpleNamespace(incident_id="x")
    res = run_architecture(arch, [(case, snapshot)], "t", tmp_path, RB)
    return res[0], (tmp_path / "t" / "x.r0.jsonl").read_text()


def test_c_lead_delegates_worker_investigates_guard_fixes_report(tmp_path, snapshot):
    lead = [
        msg("delegate", {"worker": "log_analyst", "task": "check checkout-service"}, 1),
        msg("submit_report", REPORT, 2),
    ]
    worker = [
        msg("query_logs", {"service": "checkout-service"}, 1),
        msg("report_findings", {"findings": "errors", "evidence": []}, 2),
    ]
    res, trace = _run(tmp_path, snapshot, lead, worker)
    assert res.status == "ok"
    assert res.report["severity"] == "P3" and res.report["evidence"] == []  # output guard acted
    for agent in ('"agent":"lead"', '"agent":"log_analyst"', '"agent":"guardrail"'):
        assert agent in trace


def test_c_lead_cannot_use_worker_tools(tmp_path, snapshot):
    lead = [msg("query_logs", {"service": "checkout-service"}, 1), msg("submit_report", REPORT, 2)]
    res, trace = _run(tmp_path, snapshot, lead, [])
    assert res.status == "ok" and '"allowed":false' in trace
