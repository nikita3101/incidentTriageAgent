from triage.config import cost_usd
from triage.schemas import EventType
from triage.tracing import TraceRecorder, read_trace


def test_recorder_writes_one_line_per_event(tmp_path):
    rec = TraceRecorder("run1", "case1", "B", tmp_path)
    with rec.timed() as t:
        pass
    rec.emit(
        "single",
        EventType.TOOL_CALL,
        tool_name="query_logs",
        args={"service": "api"},
        result_preview="x" * 1000,
        latency_ms=t["ms"],
    )
    rec.emit("single", EventType.FINAL_REPORT)
    events = read_trace(rec.path)
    assert [e.step for e in events] == [0, 1]
    assert len(events[0].result_preview) == 300
    assert events[0].tool_name == "query_logs"
    assert len(rec.path.read_text().strip().splitlines()) == 2


def test_unknown_model_cost_is_none_not_zero():
    assert cost_usd("model-with-no-price", 1000, 1000) is None
