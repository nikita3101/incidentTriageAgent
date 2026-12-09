from types import SimpleNamespace

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import AIMessage  # noqa: E402

from triage.architectures.b_react import SUBMIT, ReactArchitecture  # noqa: E402
from triage.harness.runner import run_architecture  # noqa: E402
from triage.world.runbooks import RunbookIndex  # noqa: E402

RB = RunbookIndex.load()
REPORT = {
    "severity": "P3",
    "cause_category": "bad_deploy",
    "owning_team": "payments",
    "evidence": [],
    "next_steps": [],
    "confidence": 0.4,
}


def msg(name, args, i):
    m = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"c{i}"}])
    m.usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    return m


class ScriptedLLM:
    """Stands in for ChatOpenAI: bind_tools returns a runnable that replays scripted messages."""

    def __init__(self, script):
        self.script, self.i, self.bound = script, 0, []

    def bind_tools(self, specs, tool_choice=None):
        self.bound.append((len(specs), tool_choice))
        return SimpleNamespace(invoke=self._invoke)

    def _invoke(self, messages):
        out = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return out


def _run(tmp_path, snapshot, script, max_steps=20):
    llm = ScriptedLLM(script)
    arch = ReactArchitecture(llm=llm, max_steps=max_steps)
    res = run_architecture(arch, [(SimpleNamespace(incident_id="x"), snapshot)], "t", tmp_path, RB)
    return res[0], tmp_path / "t" / "x.r0.jsonl"


def test_b_calls_a_tool_then_submits(tmp_path, snapshot):
    script = [
        msg("get_service_owner", {"service": "checkout-service"}, 1),
        msg(SUBMIT, REPORT, 2),
    ]
    res, trace = _run(tmp_path, snapshot, script)
    assert res.status == "ok" and res.report["severity"] == "P3"
    kinds = [
        line.split('"event_type":"')[1].split('"')[0] for line in trace.read_text().splitlines()
    ]
    assert kinds == ["llm_call", "tool_call", "llm_call"]


def test_b_unknown_tool_is_refused_and_flagged(tmp_path, snapshot):
    script = [msg("restart_service", {"service": "x"}, 1), msg(SUBMIT, REPORT, 2)]
    res, trace = _run(tmp_path, snapshot, script)
    assert res.status == "ok"
    assert '"allowed":false' in trace.read_text()


def test_b_is_forced_to_submit_at_the_step_cap(tmp_path, snapshot):
    # distinct message objects: LangGraph de-duplicates messages by id
    owner = {"service": "checkout-service"}
    script = [msg("get_service_owner", owner, 1), msg("get_service_owner", owner, 2)]
    llm = ScriptedLLM(script + [msg(SUBMIT, REPORT, 3)])
    arch = ReactArchitecture(llm=llm, max_steps=3)
    res = run_architecture(arch, [(SimpleNamespace(incident_id="x"), snapshot)], "t", tmp_path, RB)
    assert res[0].status == "ok" and llm.i == 3, res[0].error
    assert llm.bound[1] == (1, SUBMIT)  # the forced binding exposes only submit_report
