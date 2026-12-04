"""Tool argument schemas, descriptions and helpers for building LLM tool specs."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from ..schemas import (
    GetRecentChangesArgs,
    GetServiceOwnerArgs,
    QueryLogsArgs,
    SearchRunbooksArgs,
)


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetAlertsArgs(_Args):
    service: str | None = None  # omit to get alerts for every service
    minutes_back: int = Field(default=120, ge=1, le=1440)


class GetServiceDependenciesArgs(_Args):
    service: str


class GetExternalStatusArgs(_Args):
    provider: str


ARGS_MODELS: dict[str, type[BaseModel]] = {
    "query_logs": QueryLogsArgs,
    "get_recent_changes": GetRecentChangesArgs,
    "get_service_dependencies": GetServiceDependenciesArgs,
    "get_alerts": GetAlertsArgs,
    "get_external_status": GetExternalStatusArgs,
    "search_runbooks": SearchRunbooksArgs,
    "get_service_owner": GetServiceOwnerArgs,
}

TOOL_NAMES = tuple(ARGS_MODELS)

TOOL_DESCRIPTIONS: dict[str, str] = {
    "query_logs": (
        "Search recent log lines of one service. 'query' is a space-separated list of words that "
        "must all appear (matches level and message, like grep). Returns the most recent matches "
        "first, with short message previews."
    ),
    "get_recent_changes": "List deploys and configuration changes for one service in a time window.",
    "get_service_dependencies": (
        "Show what a service calls, what calls it, its external providers and its criticality."
    ),
    "get_alerts": "List metric alerts (firing or resolved) for one service or for all services.",
    "get_external_status": "Show the status-page state of an external provider.",
    "search_runbooks": "Search the runbook library; returns ids, titles and short snippets.",
    "get_service_owner": "Return the team that owns a service.",
}


def openai_tool_specs(names: tuple[str, ...] | list[str] | None = None) -> list[dict]:
    """Function-calling specs for the given tools (all by default)."""
    chosen = names or TOOL_NAMES
    return [
        {
            "type": "function",
            "function": {
                "name": n,
                "description": TOOL_DESCRIPTIONS[n],
                "parameters": ARGS_MODELS[n].model_json_schema(),
            },
        }
        for n in chosen
    ]
