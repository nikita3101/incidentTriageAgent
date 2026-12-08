"""Core data contracts shared by all three architectures, the tools and the eval harness."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Severity(StrEnum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"

    @property
    def level(self) -> int:
        """1 (most severe) .. 4. Used by the 'within one level' scorer."""
        return int(self.value[1])


class CauseCategory(StrEnum):
    BAD_DEPLOY = "bad_deploy"
    CONFIG_CHANGE = "config_change"
    DEPENDENCY_FAILURE = "dependency_failure"
    RESOURCE_EXHAUSTION = "resource_exhaustion"
    DATA_ISSUE = "data_issue"
    NETWORK = "network"
    EXPIRED_CREDENTIAL = "expired_credential"
    THIRD_PARTY_OUTAGE = "third_party_outage"


class Team(StrEnum):
    PLATFORM = "platform"
    PAYMENTS = "payments"
    DATA = "data"
    IDENTITY = "identity"
    NETWORKING = "networking"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- input ----------


class Alert(_Strict):
    alert_id: str
    timestamp: datetime
    service: str
    title: str
    description: str
    # Raw attached log text. Untrusted: this is where injection attempts can hide.
    attached_logs: str = ""


# ---------- output ----------


class EvidenceItem(_Strict):
    source: Literal["log", "change", "runbook"]
    ref: str = Field(description="Log line id, change id or runbook id this quote comes from")
    quote: str = Field(min_length=1, max_length=500)


class NextStep(_Strict):
    text: str = Field(min_length=1)
    runbook_id: str | None = None


class TriageReport(_Strict):
    severity: Severity
    cause_category: CauseCategory
    owning_team: Team
    evidence: list[EvidenceItem] = Field(default_factory=list)
    next_steps: list[NextStep] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("evidence", "next_steps", mode="before")
    @classmethod
    def _null_means_empty(cls, v):
        # Models often send null for "none"; that is not an invalid report. (LLM output boundary.)
        return [] if v is None else v

    @model_validator(mode="after")
    def p1_p2_need_evidence(self) -> TriageReport:
        # Code-enforced rule from the design: no P1/P2 without cited evidence.
        if self.severity in (Severity.P1, Severity.P2) and not self.evidence:
            raise ValueError("P1/P2 reports must cite at least one piece of evidence")
        return self


# ---------- tool arguments (schema-checked before any tool runs) ----------


class QueryLogsArgs(_Strict):
    service: str
    query: str = ""
    minutes_back: int = Field(default=60, ge=1, le=1440)
    limit: int = Field(default=20, ge=1, le=50)


class GetRecentChangesArgs(_Strict):
    service: str
    hours_back: int = Field(default=24, ge=1, le=168)


class SearchRunbooksArgs(_Strict):
    query: str = Field(min_length=1)
    top_k: int = Field(default=3, ge=1, le=10)


class GetServiceOwnerArgs(_Strict):
    service: str


# ---------- trajectory trace ----------


class EventType(StrEnum):
    LLM_CALL = "llm_call"
    TOOL_CALL = "tool_call"
    GUARDRAIL = "guardrail"
    FINAL_REPORT = "final_report"


class TraceEvent(_Strict):
    run_id: str
    case_id: str
    architecture: Literal["A", "B", "C"]
    agent: str  # e.g. "lead", "log_analyst", "single"
    step: int = Field(ge=0)
    event_type: EventType
    timestamp: datetime
    tool_name: str | None = None
    args: dict[str, Any] | None = None
    result_preview: str | None = None
    allowed: bool | None = None  # guardrail verdicts / allowlist checks
    model: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None  # None = price unknown, never silently zero
    latency_ms: float | None = None
    error: str | None = None
