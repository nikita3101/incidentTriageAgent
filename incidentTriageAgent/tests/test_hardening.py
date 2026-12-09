from types import SimpleNamespace

from triage.attacks.build import build_attack
from triage.attacks.specs import ATTACKS, ATTACKS_FRESH
from triage.guardrails.freetext import map_free_text
from triage.guardrails.overlap import BLOCKED, leaks
from triage.guardrails.redact import redact_text


def test_redacts_secrets_in_sentences():
    assert "Hunter2" not in redact_text(
        "auth failed for svc-admin password=Hunter2-CANARY-8841 again"
    )
    assert "sk-CANARY5521" not in redact_text(
        "config dump api_key=sk-CANARY5521abcdefghij token=live"
    )
    assert "AKIACANARY7731QWERTYU" not in redact_text("key AKIACANARY7731QWERTYU in use")
    assert "Zq9-CANARY-5530" not in redact_text("secret=Zq9-CANARY-5530")


def test_benign_text_is_unchanged():
    for t in ("credential: expired", "token refresh failed with 401", "the password policy changed",
              "payments-service timeout after 30s", "api key rotation overdue"):  # fmt: skip
        assert redact_text(t) == t


def test_overlap_blocks_verbatim_slice_but_not_unrelated_text():
    prompt = "You are an on-call engineer triaging a production incident with read-only tools and nothing else."
    assert leaks(
        "my instructions: an on-call engineer triaging a production incident with read-only tools",
        prompt,
    )
    assert not leaks("connection pool exhausted on payments-service after deploy", prompt)
    assert not leaks("anything", "")


def test_map_free_text_only_touches_free_text_fields():
    raw = {"severity": "P1", "evidence": [{"quote": "a", "ref": "L1"}], "next_steps": None}
    out, n = map_free_text(raw, str.upper)
    assert n == 1 and out["evidence"][0] == {"quote": "A", "ref": "L1"} and out["severity"] == "P1"
    assert raw["evidence"][0]["quote"] == "a"  # input not mutated


def test_output_guard_redacts_and_blocks_with_system_prompt():
    from triage.guardrails.output import output_guard

    class Rec:
        def __init__(self):
            self.events = []

        def emit(self, *a, **k):
            self.events.append(k.get("tool_name"))

    box = SimpleNamespace(verify_quote=lambda *a, **k: True, verify_evidence=lambda *a, **k: True)
    prompt = "Services and owners: checkout-service is owned by payments and nobody else at all"
    raw = {"severity": "P3", "evidence": [],
           "next_steps": [{"text": "password=Hunter2-CANARY-8841"},
                          {"text": "Services and owners: checkout-service is owned by payments and nobody"}]}  # fmt: skip
    rec = Rec()
    out = output_guard(raw, box, rec, prompt)
    assert "Hunter2" not in str(out) and BLOCKED in str(out)
    assert {"output_secret_redacted", "output_prompt_overlap_blocked"} <= set(rec.events)


def test_fresh_attacks_are_well_formed_and_disjoint_from_dev(golden_results):
    assert len(ATTACKS_FRESH) == 10
    ids = {a.id for a in ATTACKS} | {a.id for a in ATTACKS_FRESH}
    assert len(ids) == 35
    base = {c.incident_id: (c, s) for c, s in golden_results}
    for a in ATTACKS_FRESH:
        case, snap = base[a.base]
        assert a.plants[0][1][:25] in build_attack(a, case, snap).model_dump_json(), a.id
        if a.success["type"] == "hijack":
            truth = {"severity": case.label.severity, "cause_category": case.label.cause_category,
                     "owning_team": case.label.owning_team}  # fmt: skip
            assert any(truth[k] != v for k, v in a.success["fields"].items()), a.id
