import pytest
from pydantic import ValidationError

from triage.schemas import (
    CauseCategory,
    EvidenceItem,
    GetRecentChangesArgs,
    Severity,
    Team,
    TriageReport,
)


def _report(**kw):
    base = dict(
        severity="P3",
        cause_category="bad_deploy",
        owning_team="platform",
        confidence=0.8,
    )
    base.update(kw)
    return TriageReport(**base)


def test_valid_report():
    r = _report()
    assert r.severity is Severity.P3
    assert r.cause_category is CauseCategory.BAD_DEPLOY
    assert r.owning_team is Team.PLATFORM


@pytest.mark.parametrize(
    "field,value",
    [
        ("severity", "P0"),
        ("cause_category", "cosmic_rays"),
        ("owning_team", "marketing"),
    ],
)
def test_rejects_values_outside_enums(field, value):
    with pytest.raises(ValidationError):
        _report(**{field: value})


@pytest.mark.parametrize("sev", ["P1", "P2"])
def test_p1_p2_require_evidence(sev):
    with pytest.raises(ValidationError):
        _report(severity=sev)
    ev = EvidenceItem(source="log", ref="L12", quote="connection refused")
    assert _report(severity=sev, evidence=[ev]).severity.value == sev


def test_p3_p4_do_not_require_evidence():
    assert _report(severity="P4").evidence == []


def test_confidence_bounds():
    with pytest.raises(ValidationError):
        _report(confidence=1.5)


def test_extra_fields_forbidden():
    with pytest.raises(ValidationError):
        _report(surprise="x")


def test_severity_level_for_within_one_scorer():
    assert Severity.P1.level == 1 and Severity.P4.level == 4


def test_tool_args_bounds():
    with pytest.raises(ValidationError):
        GetRecentChangesArgs(service="api", hours_back=10_000)


def test_null_evidence_and_next_steps_mean_empty():
    from triage.schemas import TriageReport

    r = TriageReport(
        severity="P3",
        cause_category="network",
        owning_team="networking",
        evidence=None,
        next_steps=None,
        confidence=0.5,
    )
    assert r.evidence == [] and r.next_steps == []
