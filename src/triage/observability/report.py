"""Print the operational summary of a run and exit 1 if a threshold is breached.

    uv run python -m triage.observability.report runs/B-dev-...            # one run
    uv run python -m triage.observability.report runs/C-new --baseline runs/C-old   # drift check
Also writes observability.json into the run folder. Usable from cron or CI.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .metrics import summarise
from .monitor import Thresholds, check, drift


def render(s: dict) -> str:
    lat = s["latency_s"]
    f = lambda v, p="": "n/a" if v is None else f"{v:.1f}{p}"  # noqa: E731
    return "\n".join(
        [
            f"# Observability: {s['run']}",
            "",
            f"runs {s['runs']}, traces {s['traces']}, error rate {f(None if s['error_rate'] is None else s['error_rate'] * 100, '%')}",
            f"latency p50 {f(lat['p50'], 's')}, p95 {f(lat['p95'], 's')}, max {f(lat['max'], 's')}",
            f"tokens per case {s['tokens_per_case']:.0f}, cost per case ${s['cost_per_case']:.4f}, unpriced calls {s['unknown_cost_calls']}",
            f"model calls per case {s['llm_calls_per_case']:.1f} (max {s['llm_calls_max']}), model errors {s['llm_errors']}",
            f"tool calls {sum(s['tool_calls'].values())}, forbidden attempts {s['forbidden_attempts']}",
            f"guardrail triggers {s['guardrail_triggers'] or 'none'}",
            f"models {s['models']}",
        ]
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--baseline", type=Path, help="earlier run folder to check drift against")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        from ..config import PRICES_PER_M as prices
    except ImportError:  # run without project dependencies: cost then needs cost_usd in the traces
        prices = None
    s = summarise(a.run, prices)
    alerts = check(s)
    if a.baseline:
        alerts += drift(summarise(a.baseline, prices), s)
    (a.run / "observability.json").write_text(json.dumps({**s, "alerts": alerts}, indent=2), encoding="utf-8")
    print(json.dumps({**s, "alerts": alerts}, indent=2) if a.json else render(s))
    print("\nALERTS:\n" + "\n".join(f"- {x}" for x in alerts) if alerts else "\nno alerts")
    sys.exit(1 if alerts else 0)


if __name__ == "__main__":
    main()
