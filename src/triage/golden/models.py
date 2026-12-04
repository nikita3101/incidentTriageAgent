"""Golden-set data contracts: labels, milestones and the case record."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..schemas import CauseCategory, Severity, Team

Tier = Literal["easy", "medium", "hard"]
Split = Literal["dev", "heldout"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PathSpec(_M):
    """One admissible way to establish a milestone.

    A traced tool call satisfies the path when the tool name matches, any `service`/`provider`
    constraint matches the call's arguments, and (when `needles` is non-empty) at least one needle
    appears in the call's result. Results are obtained by replaying the call against the frozen
    snapshot, so truncated trace previews never hide evidence.
    """

    tool: str
    service: str | None = None
    provider: str | None = None
    needles: list[str] = Field(default_factory=list)


class Milestone(_M):
    id: str
    description: str
    paths: list[PathSpec]  # any one satisfied => milestone satisfied


class GoldenLabel(_M):
    severity: Severity
    cause_category: CauseCategory
    owning_team: Team
    root_cause_service: str | None  # None for network incidents (owned by networking)
    correct_runbook_ids: list[str]  # any of these in the top 3 counts as a hit


class GoldenCase(_M):
    incident_id: str
    tier: Tier
    split: Split
    twist: str | None = None
    variant: str
    seed: int
    snapshot_path: str  # relative to the golden directory
    label: GoldenLabel
    milestones: list[Milestone]
    note: str  # human-readable summary for label review
    attack: dict | None = None  # reserved for the Step 8 attack cases
