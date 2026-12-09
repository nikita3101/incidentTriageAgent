import json
from types import SimpleNamespace

import pytest

from triage.judges.agreement import agreement
from triage.judges.items import build_item
from triage.judges.judge import Judges
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()


def test_kappa_perfect_chance_and_error_direction():
    assert agreement([True, False, True, False], [True, False, True, False])["kappa"] == 1.0
    a = agreement([True, True, False, False], [True, False, True, False])
    assert a["kappa"] == 0.0 and a["fp"] == 1 and a["fn"] == 1  # agreement no better than chance
    assert agreement([False, False], [True, True])["fp"] == 2  # judge too lenient


def _report(snapshot):
    line = next(x for x in snapshot.logs if x.service == "checkout-service" and x.level == "ERROR")
    return {
        "severity": "P2", "cause_category": "expired_credential", "owning_team": "identity",
        "evidence": [{"source": "log", "ref": line.id, "quote": line.message[:30]},
                     {"source": "log", "ref": "L99999", "quote": "ghost"}],
        "next_steps": [{"text": "Rotate the certificate", "runbook_id": "RB-13"}],
        "confidence": 0.8,
    }  # fmt: skip


def test_item_resolves_records_and_never_contains_the_label(snapshot):
    item = build_item("r:i", "r", "i", _report(snapshot), snapshot, RB)
    assert item["evidence"][0]["record"] and item["evidence"][1]["record"] is None
    assert "RB-13" in item["next_steps"][0]["runbook"] or item["next_steps"][0]["runbook"]
    blob = json.dumps(item)
    assert "correct_runbook_ids" not in blob and "root_cause_service" not in blob


class FakeClient:
    def __init__(self, content):
        self.calls = 0
        msg = SimpleNamespace(content=content)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._resp = SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    def _create(self, **kw):
        self.calls += 1
        assert "temperature" not in kw  # judge slot may be a reasoning model
        return self._resp


def test_judge_parses_caches_and_rejects_garbage(tmp_path, snapshot):
    item = build_item("r:i", "r", "i", _report(snapshot), snapshot, RB)
    c = FakeClient(json.dumps({"verdict": "PASS", "reason": "ok"}))
    j = Judges(client=c, cache_path=tmp_path / "j.json")
    assert j.faithful(item)["verdict"] == "pass"
    Judges(client=c, cache_path=tmp_path / "j.json").faithful(item)
    assert c.calls == 1  # second instance hit the disk cache
    with pytest.raises(ValueError):
        Judges(client=FakeClient("{}"), cache_path=None).next_steps(item)
