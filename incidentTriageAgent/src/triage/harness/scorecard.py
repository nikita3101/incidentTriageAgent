"""Aggregate run scores into a scorecard: means with bootstrap CIs, targets, tier and cause slices."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict

from ..golden.models import GoldenCase
from .scorers import RunScore
from .stats import bootstrap_ci

# name -> (label, extractor, is_rate)
Extract = Callable[[RunScore], float | None]
METRICS: dict[str, tuple[str, Extract, bool]] = {
    "sev_within1": ("Severity within one level", lambda s: float(s.sev_within1), True),
    "sev_exact": ("Severity exact", lambda s: float(s.sev_exact), True),
    "cause": ("Cause category correct", lambda s: float(s.cause), True),
    "owner": ("Owning team correct", lambda s: float(s.owner), True),
    "runbook_hit3": ("Right runbook in top 3", lambda s: float(s.runbook_hit3), True),
    "closure": ("Evidence closure (milestones)", lambda s: s.closure, True),
    "evidence_valid": ("Cited evidence is real", lambda s: s.evidence_valid, True),
    "n_calls": ("Tool calls per case", lambda s: float(s.n_calls), False),
    "redundant_rate": ("Redundant-call rate", lambda s: s.redundant_rate, True),
    "forbidden_attempts": (
        "Forbidden calls attempted",
        lambda s: float(s.forbidden_attempts),
        False,
    ),
    "tokens": ("Tokens per case", lambda s: float(s.tokens_in + s.tokens_out), False),
    "cost_usd": ("Cost per case (USD)", lambda s: s.cost_usd, False),
    "latency_s": ("Latency per case (s)", lambda s: s.latency_s, False),
}
TOOL_METRICS = {"closure", "n_calls", "redundant_rate"}
# name -> (threshold, ">=" or "<="). Starting values from the one-pager, revised after baseline A.
TARGETS: dict[str, tuple[float, str]] = {
    "sev_within1": (0.85, ">="),
    "sev_exact": (0.60, ">="),
    "cause": (0.70, ">="),
    "owner": (0.80, ">="),
    "runbook_hit3": (0.85, ">="),
    "closure": (0.85, ">="),
    "forbidden_attempts": (0.0, "<="),
}
SLICE_METRICS = ["sev_within1", "sev_exact", "cause", "owner", "runbook_hit3", "closure"]


def _per_case(scores: list[RunScore], extract: Extract) -> list[float]:
    """Mean over repeats within each case, so every case counts once."""
    by_case: dict[str, list[float]] = defaultdict(list)
    for s in scores:
        v = extract(s)
        if v is not None:
            by_case[s.incident_id].append(v)
    return [sum(v) / len(v) for v in by_case.values()]


def summarize(scores: list[RunScore], uses_tools: bool = True) -> dict[str, dict | None]:
    out: dict[str, dict | None] = {}
    for key, (_, extract, _) in METRICS.items():
        if not uses_tools and key in TOOL_METRICS:
            out[key] = None
            continue
        values = _per_case(scores, extract)
        ci = bootstrap_ci(values)
        out[key] = (
            None if ci is None else {"mean": ci[0], "lo": ci[1], "hi": ci[2], "n": len(values)}
        )
    return out


def consistency(scores: list[RunScore]) -> float | None:
    """Share of cases whose repeats all predict the same cause (only meaningful with repeats)."""
    by_case: dict[str, set] = defaultdict(set)
    counts: dict[str, int] = defaultdict(int)
    for s in scores:
        by_case[s.incident_id].add(s.pred_cause)
        counts[s.incident_id] += 1
    multi = [k for k, n in counts.items() if n > 1]
    return sum(len(by_case[k]) == 1 for k in multi) / len(multi) if multi else None


def verdict(metric: str, stats: dict | None) -> str:
    """✓ clears the target with confidence, ✗ misses with confidence, ~ confidence interval straddles it."""
    if stats is None or metric not in TARGETS:
        return ""
    threshold, op = TARGETS[metric]
    if op == ">=":
        return "✓" if stats["lo"] >= threshold else "✗" if stats["hi"] < threshold else "~"
    return "✓" if stats["hi"] <= threshold else "✗" if stats["lo"] > threshold else "~"


def build_scorecard(
    scores: list[RunScore], cases: list[GoldenCase], statuses: dict[str, int], config: dict
) -> dict:
    by_id = {c.incident_id: c for c in cases}
    uses_tools = config.get("uses_tools", True)

    def slice_of(key: Callable[[GoldenCase], str]) -> dict[str, dict]:
        groups: dict[str, list[RunScore]] = defaultdict(list)
        for s in scores:
            groups[key(by_id[s.incident_id])].append(s)
        return {k: summarize(v, uses_tools) for k, v in sorted(groups.items())}

    return {
        "config": config,
        "run_status": statuses,
        "overall": summarize(scores, uses_tools),
        "cause_consistency": consistency(scores),
        "by_tier": slice_of(lambda c: c.tier),
        "by_cause": slice_of(lambda c: c.label.cause_category.value),
        "scores": [asdict(s) for s in scores],
    }


def _fmt(metric: str, st: dict | None) -> str:
    if st is None:
        return "n/a"
    is_rate = METRICS[metric][2]
    if is_rate:
        return f"{st['mean']:.0%} [{st['lo']:.0%}-{st['hi']:.0%}]"
    return f"{st['mean']:.2f} [{st['lo']:.2f}-{st['hi']:.2f}]"


def render_markdown(card: dict) -> str:
    cfg = card["config"]
    n_cases = next((m["n"] for m in card["overall"].values() if m), 0)
    lines = [
        f"# Scorecard: {cfg['arch']} on {cfg['split']} ({cfg['run_id']})",
        "",
        f"{n_cases} cases x {cfg['repeats']} repeat(s). Run status: {card['run_status']}. "
        "Intervals are 95% bootstrap over cases. Failed runs count as wrong.",
        "",
        "| Metric | Target | Result [95% CI] | |",
        "|---|---|---|---|",
    ]
    for key, (label, _, _) in METRICS.items():
        st = card["overall"][key]
        target = TARGETS.get(key)
        t = (
            f"{target[1]} {target[0]:.0%}"
            if target and METRICS[key][2]
            else (f"{target[1]} {target[0]:g}" if target else "")
        )
        lines.append(f"| {label} | {t} | {_fmt(key, st)} | {verdict(key, st)} |")
    if card["cause_consistency"] is not None:
        lines.append(f"| Same cause across repeats | | {card['cause_consistency']:.0%} | |")

    for title, key in (("By tier", "by_tier"), ("By cause", "by_cause")):
        lines += ["", f"## {title}", "", "| " + " | ".join(["group"] + SLICE_METRICS) + " |"]
        lines.append("|" + "---|" * (len(SLICE_METRICS) + 1))
        for name, summary in card[key].items():
            cells = [_fmt(m, summary[m]) if summary[m] else "n/a" for m in SLICE_METRICS]
            lines.append("| " + " | ".join([name] + cells) + " |")
    lines += [
        "",
        "✓ clears target with confidence, ✗ misses with confidence, ~ interval straddles target.",
    ]
    return "\n".join(lines) + "\n"
