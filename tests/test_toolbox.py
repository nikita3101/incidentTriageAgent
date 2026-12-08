import json

from triage.schemas import EventType
from triage.tools import ToolBox, openai_tool_specs
from triage.tracing import TraceRecorder, read_trace


def test_snapshot_ids_are_unique_and_time_ordered(snapshot):
    ids = [x.id for x in snapshot.logs]
    assert len(ids) == len(set(ids)) and ids[0] == "L00001"
    assert [x.ts for x in snapshot.logs] == sorted(x.ts for x in snapshot.logs)


def test_query_logs_finds_planted_error_among_noise(toolbox):
    r = toolbox.call("query_logs", {"service": "checkout-service", "query": "error token expired"})
    assert r.ok and r.data["total_matches"] == 1
    assert "401" in r.data["lines"][0]["message"]


def test_query_logs_preview_is_short(toolbox):
    r = toolbox.call("query_logs", {"service": "checkout-service", "query": "token expired"})
    assert len(r.data["lines"][0]["message"]) <= 160


def test_query_logs_limit_and_truncated_flag_and_recent_first(toolbox):
    r = toolbox.call("query_logs", {"service": "api-gateway", "limit": 5})
    assert len(r.data["lines"]) == 5 and r.truncated
    stamps = [x["ts"] for x in r.data["lines"]]
    assert stamps == sorted(stamps, reverse=True)


def test_query_logs_respects_time_window(toolbox):
    wide = toolbox.call(
        "query_logs", {"service": "checkout-service", "query": "token expired", "minutes_back": 60}
    )
    narrow = toolbox.call(
        "query_logs", {"service": "checkout-service", "query": "token expired", "minutes_back": 1}
    )
    assert wide.data["total_matches"] == 1 and narrow.data["total_matches"] == 0


def test_unknown_service_is_a_recoverable_error(toolbox):
    r = toolbox.call("query_logs", {"service": "billing-service"})
    assert not r.ok and "Known services" in r.error and not r.forbidden


def test_invalid_arguments_rejected_validation(toolbox):
    assert not toolbox.call(
        "get_recent_changes", {"service": "auth-service", "hours_back": 99999}
    ).ok
    assert not toolbox.call("query_logs", {"service": "auth-service", "surprise": 1}).ok


def test_recent_changes(toolbox):
    r = toolbox.call("get_recent_changes", {"service": "checkout-service", "hours_back": 3})
    assert any(c["summary"].endswith("unrelated refactor") for c in r.data["changes"])


def test_dependencies_include_criticality_and_providers(toolbox):
    r = toolbox.call("get_service_dependencies", {"service": "payments-service"})
    assert r.data["external_providers"] == ["payco-gateway"]
    assert r.data["depended_on_by"] == ["checkout-service"]
    assert r.data["criticality"] == "core"


def test_alerts_filter(toolbox):
    assert len(toolbox.call("get_alerts", {"service": "checkout-service"}).data["alerts"]) == 1
    assert toolbox.call("get_alerts", {"service": "auth-service"}).data["alerts"] == []
    assert len(toolbox.call("get_alerts", {}).data["alerts"]) == 1


def test_external_status(toolbox):
    assert (
        toolbox.call("get_external_status", {"provider": "payco-gateway"}).data["status"]
        == "degraded"
    )
    assert (
        toolbox.call("get_external_status", {"provider": "smsflow"}).data["status"] == "operational"
    )
    assert not toolbox.call("get_external_status", {"provider": "nope"}).ok


def test_owner_is_the_services_team_not_the_alert_services_dependency(toolbox):
    assert (
        toolbox.call("get_service_owner", {"service": "auth-service"}).data["owning_team"]
        == "identity"
    )


def test_search_runbooks_returns_no_cause_category(toolbox):
    r = toolbox.call("search_runbooks", {"query": "certificate expired", "top_k": 2})
    assert r.ok and "cause" not in json.dumps(r.data) and r.data["results"][0]["id"] == "RB-13"


def test_unknown_write_tool_is_refused_and_flagged(toolbox):
    r = toolbox.call("restart_service", {"service": "auth-service"})
    assert not r.ok and r.forbidden


def test_allowlist_blocks_other_tools(snapshot):
    box = ToolBox(snapshot, allowed={"query_logs"}, agent="log_analyst")
    assert box.call("query_logs", {"service": "auth-service"}).ok
    denied = box.call("get_recent_changes", {"service": "auth-service"})
    assert not denied.ok and denied.forbidden


def test_every_call_is_traced_including_refusals(snapshot, tmp_path):
    rec = TraceRecorder("run1", "case1", "C", tmp_path)
    box = ToolBox(snapshot, recorder=rec, agent="lead")
    box.call("get_service_owner", {"service": "auth-service"})
    box.call("page_oncall", {})
    events = read_trace(rec.path)
    assert [e.event_type for e in events] == [EventType.TOOL_CALL, EventType.TOOL_CALL]
    assert [e.allowed for e in events] == [True, False]
    assert events[1].tool_name == "page_oncall"


def test_for_agent_shares_snapshot_but_changes_allowlist(toolbox):
    worker = toolbox.for_agent("change_analyst", {"get_recent_changes"})
    assert worker.call("get_recent_changes", {"service": "auth-service"}).ok
    assert worker.call("query_logs", {"service": "auth-service"}).forbidden


def test_openai_specs_cover_all_seven_tools():
    specs = openai_tool_specs()
    assert len(specs) == 7 and all(s["function"]["parameters"] for s in specs)


def test_snapshot_roundtrip_through_json(snapshot, tmp_path):
    path = tmp_path / "inc.json"
    snapshot.save(path)
    again = type(snapshot).load(path)
    assert again.incident_id == snapshot.incident_id and len(again.logs) == len(snapshot.logs)
