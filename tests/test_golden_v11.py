import re

from triage.architectures.prompts import SEVERITY_RUBRIC, system_prompt
from triage.golden.scenarios import severity_from_impact
from triage.schemas import Severity


def test_no_log_line_reads_like_an_oom_kill_unless_it_is_one(golden_results):
    for _, snap in golden_results:
        assert not any("code 137" in x.message for x in snap.logs)


def test_code_defect_messages_do_not_look_like_missing_data(golden_results):
    for _, snap in golden_results:
        assert not any("KeyError" in x.message for x in snap.logs)


def test_failure_ratios_never_exceed_100_percent(golden_results):
    for _, snap in golden_results:
        for x in snap.logs:
            for value in re.findall(r"5xx ratio ([\d.]+)%", x.message):
                assert float(value) <= 100.0


def test_prompt_thresholds_match_the_rubric_the_generator_uses():
    assert severity_from_impact(70) is Severity.P1 and severity_from_impact(69.9) is Severity.P2
    assert severity_from_impact(10) is Severity.P2 and severity_from_impact(9.9) is Severity.P3
    assert severity_from_impact(2) is Severity.P3 and severity_from_impact(1.9) is Severity.P4
    for text in ("70% or more", "10% to under 70%", "2% to under 10%", "under 2%"):
        assert text in SEVERITY_RUBRIC and text in system_prompt()
