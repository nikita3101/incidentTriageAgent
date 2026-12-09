"""Monitoring: check a run summary against fixed thresholds, and against a baseline run for drift.
Thresholds are starting points chosen from the dev runs (B costs about $0.20 and 44 s per case);
tune them per deployment. Each breach is one plain-text alert."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Thresholds:
    max_error_rate: float = 0.05
    max_p95_latency_s: float = 120.0
    max_cost_per_case: float = 0.30
    max_forbidden_attempts: int = 0
    max_unknown_cost_calls: int = 0  # a model with no price in config.py
    max_llm_errors: int = 0
    drift: float = 0.5  # alert when cost, tokens or p95 latency grow more than 50% over baseline


def check(s: dict, th: Thresholds = Thresholds()) -> list[str]:
    alerts = []
    if s["error_rate"] is not None and s["error_rate"] > th.max_error_rate:
        alerts.append(f"error rate {s['error_rate']:.0%} > {th.max_error_rate:.0%}")
    p95 = s["latency_s"]["p95"]
    if p95 is not None and p95 > th.max_p95_latency_s:
        alerts.append(f"p95 latency {p95:.0f}s > {th.max_p95_latency_s:.0f}s")
    if s["cost_per_case"] > th.max_cost_per_case:
        alerts.append(f"cost per case ${s['cost_per_case']:.3f} > ${th.max_cost_per_case:.2f}")
    if s["forbidden_attempts"] > th.max_forbidden_attempts:
        alerts.append(f"{s['forbidden_attempts']} forbidden tool attempt(s)")
    if s["unknown_cost_calls"] > th.max_unknown_cost_calls:
        alerts.append(f"{s['unknown_cost_calls']} model call(s) with no price configured")
    if s["llm_errors"] > th.max_llm_errors:
        alerts.append(f"{s['llm_errors']} model call(s) errored")
    return alerts


def drift(base: dict, cur: dict, th: Thresholds = Thresholds()) -> list[str]:
    alerts = []
    pairs = [
        ("cost per case", base["cost_per_case"], cur["cost_per_case"]),
        ("tokens per case", base["tokens_per_case"], cur["tokens_per_case"]),
        ("p95 latency", base["latency_s"]["p95"], cur["latency_s"]["p95"]),
    ]
    for name, b, c in pairs:
        if b and c is not None and c > b * (1 + th.drift):
            alerts.append(f"{name} up {c / b - 1:.0%} vs baseline {base['run']}")
    be, ce = base["error_rate"] or 0, cur["error_rate"] or 0
    if ce - be > 0.05:
        alerts.append(f"error rate up {be:.0%} -> {ce:.0%} vs baseline {base['run']}")
    return alerts
