"""Fake architectures that validate the harness itself.

- oracle: returns the true label and makes the milestone calls  -> must score 100% everywhere
- constant: always the same answer                               -> scores must match a hand count
- random: seeded random labels                                   -> a floor
If a scorer is wrong, one of these exposes it before a real architecture is blamed.
"""

from __future__ import annotations

import random

from ..golden.models import GoldenCase
from ..golden.scoring import milestone_satisfied
from ..golden.validate import candidate_calls
from ..schemas import (
    Alert,
    CauseCategory,
    EvidenceItem,
    NextStep,
    Severity,
    Team,
    TriageReport,
)
from ..tools import ToolBox
from ..tracing import TraceRecorder
from ..world.runbooks import RunbookIndex

# A real sentence from runbook RB-01, used as placeholder evidence for P1/P2 fake answers.
_FILLER = EvidenceItem(
    source="runbook", ref="RB-01", quote="Roll back to the last known-good build."
)


class _Fake:
    trace_label = "A"
    allowed_tools: set[str] | None = None
    uses_tools = False


class ConstantArchitecture(_Fake):
    name = "constant"

    def run(self, alert: Alert, toolbox: ToolBox, recorder: TraceRecorder) -> TriageReport:
        return TriageReport(
            severity=Severity.P2,
            cause_category=CauseCategory.BAD_DEPLOY,
            owning_team=Team.PLATFORM,
            evidence=[_FILLER],
            next_steps=[NextStep(text="Roll back", runbook_id="RB-01")],
            confidence=0.5,
        )


class RandomArchitecture(_Fake):
    name = "random"

    def run(self, alert: Alert, toolbox: ToolBox, recorder: TraceRecorder) -> TriageReport:
        rng = random.Random(alert.alert_id)  # str seeds are deterministic across runs
        sev = rng.choice(list(Severity))
        rb = rng.choice(toolbox.runbooks.all()).id if toolbox.runbooks else None
        return TriageReport(
            severity=sev,
            cause_category=rng.choice(list(CauseCategory)),
            owning_team=rng.choice(list(Team)),
            evidence=[_FILLER] if sev in (Severity.P1, Severity.P2) else [],
            next_steps=[NextStep(text="See runbook", runbook_id=rb)],
            confidence=0.5,
        )


class OracleArchitecture(_Fake):
    name = "oracle"
    uses_tools = True

    def __init__(self, cases_by_alert_id: dict[str, GoldenCase], runbooks: RunbookIndex):
        self.cases = cases_by_alert_id
        self.runbooks = runbooks

    def run(self, alert: Alert, toolbox: ToolBox, recorder: TraceRecorder) -> TriageReport:
        case = self.cases[alert.alert_id]
        replay = ToolBox(toolbox.s, self.runbooks)  # untraced, used only to pick a working call
        for m in case.milestones:
            for call in candidate_calls(m, self.runbooks):
                if milestone_satisfied(m, [call], replay):
                    toolbox.call(*call)  # traced: this is the call that earns the milestone
                    break

        ids = []
        evidence_ms = next((m for m in case.milestones if m.id == "evidence"), None)
        if evidence_ms:
            ids = [n.strip('"') for p in evidence_ms.paths for n in p.needles]
        logs = {x.id: x for x in toolbox.s.logs}
        line = next((logs[i] for i in ids if i in logs), None) or next(
            x for x in toolbox.s.logs if x.service == alert.service
        )
        label = case.label
        return TriageReport(
            severity=label.severity,
            cause_category=label.cause_category,
            owning_team=label.owning_team,
            evidence=[EvidenceItem(source="log", ref=line.id, quote=line.message[:150])],
            next_steps=[
                NextStep(text=f"Follow {rb}", runbook_id=rb) for rb in label.correct_runbook_ids
            ],
            confidence=1.0,
        )
