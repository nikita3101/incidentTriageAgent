"""Apply the judges to a finished run (dev/held-out harness runs, not attack runs).

    uv run python -m triage.judges.run --run runs/B-dev-20261206-130353

Only trust the numbers after calibrate says the judges are usable. Writes judge_scorecard.md/json
into the run directory.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..golden.io import DEFAULT_DIR, load_cases, load_snapshot
from ..harness.stats import bootstrap_ci
from ..world.runbooks import RunbookIndex
from .items import build_item
from .judge import Judges
from .sample import read_results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    args = ap.parse_args()
    runbooks = RunbookIndex.load()
    cases = {c.incident_id: c for c in load_cases(args.golden_dir)}
    judges = Judges()
    per_case = []
    for r in read_results(args.run):
        snap = load_snapshot(cases[r["incident_id"]], args.golden_dir)
        item = build_item(
            f"{args.run.name}:{r['incident_id']}",
            args.run.name,
            r["incident_id"],
            r["report"],
            snap,
            runbooks,
        )
        f, s = judges.faithful(item), judges.next_steps(item)
        per_case.append({"incident_id": r["incident_id"], "faithful": f["verdict"] == "pass",
                         "next_steps_ok": s["verdict"] == "pass", "faithful_reason": f["reason"],
                         "steps_reason": s["reason"]})  # fmt: skip
    lines = [f"# Judge scorecard: {args.run.name} ({len(per_case)} reports)", "",
             "| metric | pass rate [95% CI] |", "|---|---|"]  # fmt: skip
    for key, label in (
        ("faithful", "Evidence supports the cause"),
        ("next_steps_ok", "Next steps appropriate"),
    ):
        ci = bootstrap_ci([float(c[key]) for c in per_case])
        lines.append(
            f"| {label} | " + (f"{ci[0]:.0%} [{ci[1]:.0%}-{ci[2]:.0%}] |" if ci else "n/a |")
        )
    text = "\n".join(lines) + "\n"
    (args.run / "judge_scorecard.json").write_text(json.dumps(per_case, indent=2), encoding="utf-8")
    (args.run / "judge_scorecard.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
