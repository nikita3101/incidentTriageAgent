import json
from types import SimpleNamespace

from triage.architectures import RagArchitecture
from triage.harness.runner import run_architecture
from triage.retrieval.embedders import HashingEmbedder
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()

REPORT = {
    "severity": "P3",
    "cause_category": "bad_deploy",
    "owning_team": "payments",
    "evidence": [],
    "next_steps": [{"text": "Roll back", "runbook_id": "RB-01"}],
    "confidence": 0.4,
}


class FakeClient:
    def __init__(self, content):
        self.calls = []
        msg = SimpleNamespace(content=content)
        self.resp = SimpleNamespace(
            choices=[SimpleNamespace(message=msg)],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
        )
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        return self.resp


def _case(tmp_path, snapshot, content):
    from triage.golden.models import GoldenCase  # noqa: F401  (only for typing parity)

    client = FakeClient(content)
    arch = RagArchitecture(RB, client=client, embedder=HashingEmbedder())
    case = SimpleNamespace(incident_id="inc-x")
    res = run_architecture(arch, [(case, snapshot)], "t", tmp_path, RB)
    return res[0], client


def test_a_makes_one_llm_call_and_traces_it(tmp_path, snapshot):
    res, client = _case(tmp_path, snapshot, json.dumps(REPORT))
    assert res.status == "ok" and res.report["severity"] == "P3"
    assert len(client.calls) == 1
    sys_msg = client.calls[0]["messages"][0]["content"]
    assert "get_service_owner" not in sys_msg  # no tool talk; A has no tools
    trace = (tmp_path / "t" / "inc-x.r0.jsonl").read_text().splitlines()
    assert len(trace) == 1 and '"llm_call"' in trace[0]


def test_a_bad_json_is_recorded_as_error(tmp_path, snapshot):
    res, _ = _case(tmp_path, snapshot, "not json")
    assert res.status == "error"


def test_a_p1_without_evidence_is_invalid(tmp_path, snapshot):
    res, _ = _case(tmp_path, snapshot, json.dumps({**REPORT, "severity": "P1"}))
    assert res.status == "invalid"
