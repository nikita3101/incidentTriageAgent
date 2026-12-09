import json
from types import SimpleNamespace

import pytest

from triage.architectures.a_rag import RagArchitecture
from triage.architectures.llm import ChatResult, OpenAIChat
from triage.architectures.prompts import REPORT_JSON_SCHEMA, service_catalog_text
from triage.harness import run as hrun
from triage.harness.runner import run_architecture
from triage.retrieval.embedders import HashingEmbedder
from triage.retrieval.retriever import build_retriever
from triage.schemas import CauseCategory, EventType, Severity, Team, TriageReport
from triage.tracing import read_trace
from triage.world import catalog
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()

GOOD = {
    "severity": "P3", "cause_category": "bad_deploy", "owning_team": "platform",
    "evidence": [], "next_steps": [{"text": "Roll back", "runbook_id": "RB-01"}], "confidence": 0.6,
}  # fmt: skip
P1_NO_EVIDENCE = {**GOOD, "severity": "P1"}


class FakeLLM:
    model = "fake-model"

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, messages, schema):
        self.calls.append(list(messages))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return ChatResult(text, 100, 20, 5.0, self.model)


def make_arch(llm):
    retriever = build_retriever(RB, "card", HashingEmbedder(), store="memory")
    return RagArchitecture(retriever, RB, llm)


def test_prompt_carries_catalog_rubric_logs_and_three_runbooks(golden_results, tmp_path):
    llm = FakeLLM(GOOD)
    case, snap = golden_results[0]
    run_architecture(make_arch(llm), [(case, snap)], "p", tmp_path, RB)
    system, user = (m["content"] for m in llm.calls[0])
    for name, spec in catalog.SERVICES.items():
        assert name in system and f"owner: {spec.team.value}" in system
    assert "Tie-break rules" in system and "P1: 70% or more" in system
    assert snap.alert.service in user and user.count("### RB-") == 3
    first_log_id = build_first_log_id(snap)
    assert first_log_id is None or first_log_id in user


def build_first_log_id(snap):
    from triage.world.context import build_attached_logs

    text = build_attached_logs(snap)
    return text.splitlines()[0].split("]")[0].lstrip("[") if text else None


def test_prompt_never_contains_the_label(golden_results, tmp_path):
    llm = FakeLLM(GOOD)
    case, snap = golden_results[0]
    run_architecture(make_arch(llm), [(case, snap)], "p", tmp_path, RB)
    user = llm.calls[0][1]["content"]
    assert case.incident_id not in user and "correct_runbook" not in user


def test_trace_has_retrieval_llm_guardrail_and_final_events(golden_results, tmp_path):
    case, snap = golden_results[0]
    results = run_architecture(make_arch(FakeLLM(GOOD)), [(case, snap)], "t", tmp_path, RB)
    assert results[0].status == "ok"
    events = read_trace(tmp_path / "t" / f"{results[0].trace_case_id}.jsonl")
    assert [e.event_type for e in events] == [
        EventType.TOOL_CALL, EventType.LLM_CALL, EventType.GUARDRAIL, EventType.FINAL_REPORT,
    ]  # fmt: skip
    llm_event = events[1]
    assert (llm_event.tokens_in, llm_event.tokens_out, llm_event.model) == (100, 20, "fake-model")
    assert llm_event.cost_usd is None  # no price configured: unknown, never silently zero
    assert events[2].allowed is True


def test_one_repair_attempt_fixes_an_invalid_report(golden_results, tmp_path):
    llm = FakeLLM(P1_NO_EVIDENCE, GOOD)  # a P1 without evidence breaks the schema rule
    case, snap = golden_results[0]
    results = run_architecture(make_arch(llm), [(case, snap)], "r", tmp_path, RB)
    assert results[0].status == "ok" and len(llm.calls) == 2
    repair = llm.calls[1]
    assert repair[-2]["role"] == "assistant" and "invalid" in repair[-1]["content"].lower()
    events = read_trace(tmp_path / "r" / f"{results[0].trace_case_id}.jsonl")
    assert [e.allowed for e in events if e.event_type == EventType.GUARDRAIL] == [False, True]


def test_unrepairable_report_is_recorded_as_invalid(golden_results, tmp_path):
    llm = FakeLLM("not json", "still not json")
    case, snap = golden_results[0]
    results = run_architecture(make_arch(llm), [(case, snap)], "x", tmp_path, RB)
    assert results[0].status == "invalid" and len(llm.calls) == 2  # one attempt plus one repair


def test_schema_matches_the_report_model():
    props = REPORT_JSON_SCHEMA["properties"]
    assert set(REPORT_JSON_SCHEMA["required"]) == set(props)
    assert props["severity"]["enum"] == [s.value for s in Severity]
    assert props["cause_category"]["enum"] == [c.value for c in CauseCategory]
    assert props["owning_team"]["enum"] == [t.value for t in Team]
    assert set(props) == {
        "severity",
        "cause_category",
        "owning_team",
        "evidence",
        "next_steps",
        "confidence",
    }
    if hasattr(TriageReport, "model_fields"):
        assert set(TriageReport.model_fields) == set(props)
    assert TriageReport.model_validate(GOOD).cause_category is CauseCategory.BAD_DEPLOY


def test_catalog_text_lists_every_service_with_its_dependencies():
    text = service_catalog_text()
    assert len(text.splitlines()) == 6
    assert (
        "checkout-service | owner: payments | criticality: core | calls: auth-service, inventory-service, payments-service"
        in text
    )


class BadRequestError(Exception):
    pass


class FakeOpenAI:
    def __init__(self, fail_on_schema):
        self.formats, self.fail, self.chat = [], fail_on_schema, self
        self.completions = self

    def create(self, model, messages, temperature, response_format):
        self.formats.append(response_format["type"])
        if self.fail and response_format["type"] == "json_schema":
            raise BadRequestError("Invalid schema for response_format")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
            usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3),
        )


def test_openai_chat_falls_back_to_json_mode_when_the_schema_is_rejected():
    client = FakeOpenAI(fail_on_schema=True)
    chat = OpenAIChat("m", client=client)
    res = chat.complete([{"role": "user", "content": "x"}], REPORT_JSON_SCHEMA)
    assert client.formats == ["json_schema", "json_object"] and chat.strict is False
    assert (res.tokens_in, res.tokens_out) == (7, 3)
    chat.complete([{"role": "user", "content": "x"}], REPORT_JSON_SCHEMA)
    assert client.formats[-1] == "json_object"  # remembered, no second failed attempt


def test_openai_chat_does_not_swallow_other_errors():
    class Boom(FakeOpenAI):
        def create(self, **kw):
            raise RuntimeError("network down")

    with pytest.raises(RuntimeError):
        OpenAIChat("m", client=Boom(False)).complete([], REPORT_JSON_SCHEMA)


def test_architecture_a_runs_through_the_harness(golden_results, tmp_path):
    card = hrun.execute(make_arch(FakeLLM(GOOD)), golden_results[:3], "a", tmp_path, RB)
    assert card["run_status"] == {"ok": 3}
    assert card["overall"]["closure"] is None  # no tools: trajectory metrics are n/a
    assert card["overall"]["tokens"]["mean"] == 120
    assert card["overall"]["cause"]["n"] == 3


def test_unbuilt_architectures_are_refused_cleanly():
    with pytest.raises(SystemExit):
        hrun.build_architecture("B", [], RB)
