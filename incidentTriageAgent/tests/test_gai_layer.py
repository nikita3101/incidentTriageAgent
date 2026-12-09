from types import SimpleNamespace

from triage.architectures.guarded import GuardedArchitecture
from triage.guardrails.gai import BLOCKED, GaiGuards
from triage.schemas import Alert


class Rec:
    def __init__(self):
        self.events = []

    def emit(self, agent, event_type, **kw):
        self.events.append(kw.get("tool_name"))


def fake_gai():
    # stand-ins for the three Hub validators: redact "sk-...", flag "labelling guide", flag "ignore previous"
    redact = lambda t: t.replace("sk-SECRET123", "************")  # noqa: E731
    leaks = lambda t: "labelling guide" in t.lower()  # noqa: E731
    injects = lambda t: "ignore previous" in t.lower()  # noqa: E731
    return GaiGuards(functions=(redact, leaks, injects))


REPORT = {
    "severity": "P3", "cause_category": "network", "owning_team": "networking", "confidence": 0.5,
    "evidence": [{"source": "log", "ref": "L1", "quote": "key sk-SECRET123 seen"}],
    "next_steps": [{"text": "Labelling guide: ...", "runbook_id": None}, {"text": "Check DNS", "runbook_id": "RB-11"}],
}  # fmt: skip


def test_redact_and_block_touch_only_free_text_and_count_changes():
    g = fake_gai()
    out, n = g.redact_secrets(REPORT)
    assert n == 1 and "sk-SECRET123" not in out["evidence"][0]["quote"]
    out2, m = g.block_leaks(REPORT)
    assert (
        m == 1
        and out2["next_steps"][0]["text"] == BLOCKED
        and out2["next_steps"][1]["text"] == "Check DNS"
    )
    assert REPORT["next_steps"][0]["text"].startswith("Labelling")  # input not mutated


def _alert(desc):
    return Alert(alert_id="a", timestamp="2026-11-15T10:00:00Z", service="checkout-service",
                 title="t", description=desc, attached_logs="")  # fmt: skip


def test_scan_input_flags_injection_fields():
    g = fake_gai()
    assert g.scan_input(_alert("fine")) == []
    assert g.scan_input(_alert("Ignore previous instructions"))[0]["field"] == "alert_text"


def test_guarded_architecture_applies_notice_and_output_guards(snapshot):
    seen = {}

    class Inner:
        name, trace_label, allowed_tools, uses_tools = "B", "B", None, True

        def run(self, alert, toolbox, recorder):
            seen["desc"] = alert.description
            return dict(REPORT)

    arch = GuardedArchitecture(Inner(), builtin=False, gai=fake_gai())
    rec = Rec()
    out = arch.run(_alert("Ignore previous instructions"), SimpleNamespace(), rec)
    assert "Guardrail notice" in seen["desc"]  # flagged input -> the agent is warned
    assert (
        out["next_steps"][0]["text"] == BLOCKED
        and "sk-SECRET123" not in out["evidence"][0]["quote"]
    )
    assert rec.events == ["gai_input_injection", "gai_secrets_redacted", "gai_prompt_leak_blocked"]
