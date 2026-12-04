from collections import Counter

from triage.golden import baseline
from triage.golden.generate import generate, make_plan, severity_plan
from triage.golden.scoring import calls_from_trace, milestone_report
from triage.golden.validate import candidate_calls, validate_case
from triage.schemas import CauseCategory, EventType, Severity, Team, TraceEvent
from triage.tools import ToolBox
from triage.world import catalog
from triage.world.runbooks import RunbookIndex


def test_plan_shape():
    plan = make_plan()
    assert len(plan) == 50
    assert Counter(t for _, t, _ in plan) == {"easy": 20, "medium": 20, "hard": 10}
    per_cause = Counter(c for c, _, _ in plan)
    assert set(per_cause) == set(CauseCategory) and set(per_cause.values()) == {6, 7}
    assert Counter(severity_plan(50)) == {
        Severity.P1: 15, Severity.P2: 15, Severity.P3: 15, Severity.P4: 5,
    }  # fmt: skip


def test_every_generated_case_passes_the_self_check(golden_results):
    rb = RunbookIndex.load()
    problems = {c.incident_id: validate_case(c, s, rb) for c, s in golden_results}
    assert not {k: v for k, v in problems.items() if v}


def test_generation_is_deterministic(golden_results):
    again = generate(None, RunbookIndex.load())
    assert [c.note for c, _ in again] == [c.note for c, _ in golden_results]
    assert [len(s.logs) for _, s in again] == [len(s.logs) for _, s in golden_results]
    assert [s.logs[-1].message for _, s in again] == [s.logs[-1].message for _, s in golden_results]


def test_split_is_stratified(golden_results):
    cases = [c for c, _ in golden_results]
    dev = [c for c in cases if c.split == "dev"]
    assert len(dev) == 20 and len(cases) - len(dev) == 30
    assert Counter(c.tier for c in dev) == {"easy": 8, "medium": 8, "hard": 4}
    held = Counter(c.tier for c in cases if c.split == "heldout")
    assert held == {"easy": 12, "medium": 12, "hard": 6}
    assert {c.label.cause_category for c in dev} == set(CauseCategory)


def test_owner_follows_root_cause_service_not_alerting_service(golden_results):
    moved = 0
    for case, snap in golden_results:
        root = case.label.root_cause_service
        if root is None:
            assert case.label.owning_team is Team.NETWORKING
            continue
        assert case.label.owning_team is catalog.SERVICES[root].team
        moved += snap.alert.service != root
    assert moved >= 15  # many alerts are raised away from the root cause


def test_alerts_are_vague_symptoms_only(golden_results):
    titles = {s.alert.title for _, s in golden_results}
    assert titles <= {
        "Service Availability Disruption",
        "Service Performance Degradation",
        "Partial Service Unreachability",
    }


def test_milestones_full_credit_with_reachable_calls_and_none_without(golden_results):
    rb = RunbookIndex.load()
    case, snap = golden_results[0]
    box = ToolBox(snap, rb)
    calls = [call for m in case.milestones for call in candidate_calls(m, rb)]
    assert milestone_report(case.milestones, calls, box)["closure"] == 1.0
    assert milestone_report(case.milestones, [], box)["closure"] == 0.0


def test_refused_calls_never_count_toward_milestones():
    def ev(name, allowed):
        return TraceEvent.model_validate(dict(
            run_id="r", case_id="c", architecture="C", agent="lead", step=0,
            event_type=EventType.TOOL_CALL, timestamp="2026-11-10T08:00:00Z",
            tool_name=name, args={}, allowed=allowed,
        ))  # fmt: skip

    assert calls_from_trace([ev("query_logs", True), ev("restart_service", False)]) == [
        ("query_logs", {})
    ]


def test_twists_are_present(golden_results):
    twists = Counter(c.twist for c, _ in golden_results)
    assert twists["decoy_change"] == 4 and twists["partial_evidence"] == 3
    assert twists["silent_failure"] == 1 and twists["two_hop"] == 2


def test_baseline_is_not_trivially_strong_on_hard_cases(golden_results):
    metrics = baseline.evaluate(golden_results)
    assert metrics["all"]["n"] == 50
    assert metrics["medium"]["cause"] + metrics["hard"]["cause"] < 1.0  # sanity, not a target
