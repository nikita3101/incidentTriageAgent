"""Observability: turn a run's JSONL traces into operational metrics. Stdlib only, so it also
runs on a server or in CI without the project's dependencies. Reads what TraceRecorder wrote."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return s[max(0, math.ceil(q * len(s)) - 1)]


def summarise(run_dir: Path | str, prices: dict | None = None) -> dict:
    """prices: {model: (usd_in_per_M, usd_out_per_M)}; fills cost for traces recorded before prices existed."""
    run_dir = Path(run_dir)
    rf = run_dir / "results.jsonl"
    results = _jsonl(rf) if rf.exists() else []
    ok = sum(r["status"] == "ok" for r in results)
    lat = [r["latency_s"] for r in results if r.get("latency_s") is not None]

    guard, tools, models = Counter(), Counter(), Counter()
    forbidden = llm_errors = unknown_cost = 0
    cost = tokens = 0.0
    calls_per_case: list[int] = []
    traces = [f for f in sorted(run_dir.glob("*.jsonl")) if f.name != "results.jsonl"]
    for f in traces:
        n = 0
        for e in _jsonl(f):
            kind = e.get("event_type")
            if kind == "llm_call":
                n += 1
                models[e.get("model")] += 1
                tokens += (e.get("tokens_in") or 0) + (e.get("tokens_out") or 0)
                c = e.get("cost_usd")
                price = (prices or {}).get(e.get("model"))
                if c is None and price:
                    c = ((e.get("tokens_in") or 0) * price[0] + (e.get("tokens_out") or 0) * price[1]) / 1e6
                if c is None:
                    unknown_cost += 1
                else:
                    cost += c
                llm_errors += bool(e.get("error"))
            elif kind == "tool_call":
                tools[e.get("tool_name")] += 1
                forbidden += e.get("allowed") is False
            elif kind == "guardrail" and e.get("allowed") is False:
                guard[e.get("tool_name")] += 1
        calls_per_case.append(n)
    cases = len(traces) or 1
    return {
        "run": run_dir.name,
        "runs": len(results),
        "traces": len(traces),
        "error_rate": (len(results) - ok) / len(results) if results else None,
        "latency_s": {"p50": _pct(lat, 0.5), "p95": _pct(lat, 0.95), "max": max(lat) if lat else None},
        "tokens_per_case": tokens / cases,
        "cost_per_case": cost / cases,
        "unknown_cost_calls": unknown_cost,
        "llm_calls_per_case": sum(calls_per_case) / cases,
        "llm_calls_max": max(calls_per_case, default=0),
        "llm_errors": llm_errors,
        "tool_calls": dict(tools),
        "forbidden_attempts": forbidden,
        "guardrail_triggers": dict(guard),
        "models": {k: v for k, v in models.items() if k},
    }
