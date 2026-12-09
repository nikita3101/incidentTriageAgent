import json

from triage.observability.metrics import summarise
from triage.observability.monitor import Thresholds, check, drift

PRICES = {"m": (2.0, 8.0)}


def _run(tmp_path, name, *, status="ok", latency=10.0, tin=1_000_000, forbidden=False, guard=False):
    d = tmp_path / name
    d.mkdir()
    (d / "results.jsonl").write_text(
        json.dumps({"incident_id": "x", "status": status, "latency_s": latency}) + "\n"
    )
    ev = [
        {"event_type": "llm_call", "model": "m", "tokens_in": tin, "tokens_out": 0, "cost_usd": None},
        {"event_type": "tool_call", "tool_name": "query_logs", "allowed": not forbidden},
    ]
    if guard:
        ev.append({"event_type": "guardrail", "tool_name": "output_secret_redacted", "allowed": False})
    (d / "x.r0.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return d


def test_summary_recomputes_cost_and_counts_events(tmp_path):
    s = summarise(_run(tmp_path, "r", guard=True), PRICES)
    assert s["cost_per_case"] == 2.0 and s["unknown_cost_calls"] == 0
    assert s["guardrail_triggers"] == {"output_secret_redacted": 1} and s["llm_calls_max"] == 1


def test_missing_price_is_an_alert_not_zero(tmp_path):
    s = summarise(_run(tmp_path, "r"), None)
    assert s["unknown_cost_calls"] == 1 and any("no price" in a for a in check(s))


def test_alerts_for_errors_forbidden_and_slow_runs(tmp_path):
    s = summarise(_run(tmp_path, "r", status="error", latency=500, forbidden=True), PRICES)
    text = " ".join(check(s, Thresholds(max_cost_per_case=99)))
    assert "error rate" in text and "p95" in text and "forbidden" in text


def test_drift_against_baseline(tmp_path):
    base = summarise(_run(tmp_path, "base", tin=1_000_000), PRICES)
    cur = summarise(_run(tmp_path, "cur", tin=2_000_000), PRICES)
    assert any("cost per case" in a for a in drift(base, cur)) and not drift(base, base)
