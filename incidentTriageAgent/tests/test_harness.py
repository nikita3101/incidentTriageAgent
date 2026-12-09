import time

import pytest

from triage.harness import fakes
from triage.harness import run as hrun
from triage.harness.scorecard import render_markdown, verdict
from triage.harness.scorers import evidence_valid_fraction, top3_runbooks
from triage.harness.stats import bootstrap_ci
from triage.schemas import (
    CauseCategory,
    EvidenceItem,
    NextStep,
    Severity,
    Team,
    TriageReport,
)
from triage.world.runbooks import RunbookIndex


def close(a, b):
    return abs(a - b) < 1e-9


def _run(arch, pairs, tmp_path, run_id="t", **kw):
    return hrun.execute(arch, pairs, run_id, tmp_path, RunbookIndex.load(), **kw)


# ---------------- the three self-test architectures ----------------


def test_oracle_scores_full_marks_everywhere(golden_results, tmp_path):
    rb = RunbookIndex.load()
    arch = hrun.build_architecture("oracle", golden_results, rb)
    card = hrun.execute(arch, golden_results, "oracle", tmp_path, rb)
    for metric in ("sev_within1", "sev_exact", "cause", "owner", "runbook_hit3", "closure",
                   "evidence_valid"):  # fmt: skip
        assert close(card["overall"][metric]["mean"], 1.0), metric
    assert card["overall"]["forbidden_attempts"]["mean"] == 0
    assert card["run_status"] == {"ok": 50}


def test_constant_matches_a_hand_count(golden_results, tmp_path):
    cases = [c for c, _ in golden_results]
    card = _run(fakes.ConstantArchitecture(), golden_results, tmp_path)
    o = card["overall"]
    n = len(cases)
    assert close(
        o["cause"]["mean"],
        sum(c.label.cause_category is CauseCategory.BAD_DEPLOY for c in cases) / n,
    )
    assert close(o["sev_exact"]["mean"], sum(c.label.severity is Severity.P2 for c in cases) / n)
    assert close(
        o["sev_within1"]["mean"], sum(abs(2 - c.label.severity.level) <= 1 for c in cases) / n
    )
    assert close(o["owner"]["mean"], sum(c.label.owning_team is Team.PLATFORM for c in cases) / n)
    assert close(
        o["runbook_hit3"]["mean"], sum("RB-01" in c.label.correct_runbook_ids for c in cases) / n
    )
    assert o["closure"] is None  # tool-less architectures have no trajectory metrics


def test_random_is_a_floor(golden_results, tmp_path):
    card = _run(fakes.RandomArchitecture(), golden_results, tmp_path)
    assert 0.0 <= card["overall"]["cause"]["mean"] < 0.35


# ---------------- failure handling ----------------


class Boom(fakes._Fake):
    name = "boom"

    def run(self, alert, toolbox, recorder):
        raise RuntimeError("kaput")


class Invalid(fakes._Fake):
    name = "invalid"

    def run(self, alert, toolbox, recorder):
        return {"severity": "P9"}


class Slow(fakes._Fake):
    name = "slow"

    def run(self, alert, toolbox, recorder):
        time.sleep(2)


def test_crash_invalid_and_timeout_are_recorded_and_counted_wrong(golden_results, tmp_path):
    pairs = golden_results[:3]
    for arch, status, kw in ((Boom(), "error", {}), (Invalid(), "invalid", {}),
                             (Slow(), "timeout", {"timeout_s": 0.2})):  # fmt: skip
        card = _run(arch, pairs, tmp_path, run_id=arch.name, **kw)
        assert card["run_status"] == {status: 3}
        for metric in ("sev_within1", "sev_exact", "cause", "owner", "runbook_hit3"):
            assert card["overall"][metric]["mean"] == 0.0


def test_held_out_requires_final_flag():
    hrun.check_split_allowed("dev", False)
    hrun.check_split_allowed("heldout", True)
    with pytest.raises(SystemExit):
        hrun.check_split_allowed("heldout", False)
    with pytest.raises(SystemExit):
        hrun.check_split_allowed("all", False)


# ---------------- repeats, scorecard, stats ----------------


def test_repeats_count_each_case_once_and_report_consistency(golden_results, tmp_path):
    card = _run(fakes.RandomArchitecture(), golden_results[:5], tmp_path, repeats=3)
    assert card["overall"]["cause"]["n"] == 5  # cases, not runs
    assert len(card["scores"]) == 15
    assert card["cause_consistency"] == 1.0  # the random fake is seeded per alert


def test_markdown_scorecard_has_targets_and_verdicts(golden_results, tmp_path):
    rb = RunbookIndex.load()
    card = hrun.execute(
        hrun.build_architecture("oracle", golden_results, rb), golden_results, "o", tmp_path, rb
    )
    md = render_markdown(card)
    assert "Severity exact" in md and ">= 60%" in md and "✓" in md and "## By tier" in md


def test_verdict_uses_the_confidence_interval():
    assert verdict("cause", {"mean": 0.8, "lo": 0.72, "hi": 0.9}) == "✓"
    assert verdict("cause", {"mean": 0.5, "lo": 0.4, "hi": 0.6}) == "✗"
    assert verdict("cause", {"mean": 0.7, "lo": 0.55, "hi": 0.85}) == "~"
    assert verdict("forbidden_attempts", {"mean": 0.0, "lo": 0.0, "hi": 0.0}) == "✓"
    assert verdict("n_calls", {"mean": 3.0, "lo": 2.0, "hi": 4.0}) == ""  # no target


def test_bootstrap_ci_properties():
    assert bootstrap_ci([]) is None
    assert bootstrap_ci([1.0] * 10) == (1.0, 1.0, 1.0)
    mean, lo, hi = bootstrap_ci([0.0, 1.0] * 10)
    assert lo < mean < hi and close(mean, 0.5)
    assert bootstrap_ci([0.0, 1.0] * 10) == (mean, lo, hi)  # deterministic


# ---------------- deterministic scorers ----------------


def _report(evidence, sev="P3", steps=()):
    return TriageReport(
        severity=sev, cause_category="bad_deploy", owning_team="platform",
        evidence=evidence, next_steps=list(steps), confidence=0.5,
    )  # fmt: skip


def test_evidence_validity(snapshot):
    rb = RunbookIndex.load()
    line = next(x for x in snapshot.logs if "token expired" in x.message)
    good = EvidenceItem(source="log", ref=line.id, quote="401 token expired")
    truncated = EvidenceItem(
        source="log", ref=line.id, quote="call to auth-service failed: 401 token…"
    )
    fake_ref = EvidenceItem(source="log", ref="L99999", quote="401 token expired")
    wrong_quote = EvidenceItem(source="log", ref=line.id, quote="disk is full")
    assert evidence_valid_fraction(_report([good, truncated]), snapshot, rb) == 1.0
    assert (
        evidence_valid_fraction(_report([good, fake_ref, wrong_quote, truncated]), snapshot, rb)
        == 0.5
    )
    assert evidence_valid_fraction(_report([]), snapshot, rb) is None
    change = snapshot.changes[0]
    ok = EvidenceItem(source="change", ref=change.id, quote=change.summary[:20])
    assert evidence_valid_fraction(_report([ok]), snapshot, rb) == 1.0


def test_top3_runbooks_keeps_order_and_distinct_ids():
    steps = [
        NextStep(text="a", runbook_id=r)
        for r in ("RB-03", "RB-03", None, "RB-04", "RB-05", "RB-06")
    ]
    assert top3_runbooks(_report([], steps=steps)) == ["RB-03", "RB-04", "RB-05"]
