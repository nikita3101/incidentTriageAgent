from triage.harness import errors as er
from triage.harness import fakes
from triage.harness import run as hrun
from triage.harness.errors import build_rows, confusion, load_results, render
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()


def test_rows_confusions_and_report_for_a_constant_answer(golden_results, tmp_path):
    pairs = golden_results[:12]
    hrun.execute(fakes.ConstantArchitecture(), pairs, "c", tmp_path, RB)
    cases = {c.incident_id: c for c, _ in pairs}
    rows = build_rows(cases, load_results(tmp_path / "c"))
    assert len(rows) == 12 and all(r["pred_cause"] == "bad_deploy" for r in rows)
    assert all(r["cause_ok"] == (r["true_cause"] == "bad_deploy") for r in rows)
    conf = confusion(rows, "true_cause", "pred_cause")
    assert sum(sum(c.values()) for c in conf.values()) == 12
    text = render(rows, "c")
    assert "Per case" in text and "## Cause (rows = truth" in text and "bad_deploy" in text
    assert "Most common wrong causes" in text


def test_failed_runs_show_as_failed_not_missing(golden_results, tmp_path):
    class Boom(fakes._Fake):
        name = "boom"

        def run(self, alert, toolbox, recorder):
            raise RuntimeError("x")

    pairs = golden_results[:2]
    hrun.execute(Boom(), pairs, "b", tmp_path, RB)
    rows = build_rows({c.incident_id: c for c, _ in pairs}, load_results(tmp_path / "b"))
    assert all(r["status"] == "error" and not r["cause_ok"] for r in rows)
    assert "(failed)" in render(rows, "b")
    assert er.confusion(rows, "true_sev", "pred_sev")
