"""Build the sheet you label by hand (20 reports from existing B/C runs).

    uv run python -m triage.judges.sample --runs runs/B-dev-... runs/C-dev-...

Writes evals/judge/human_labels.csv (blank label columns), items.jsonl (what the judge sees) and
INSTRUCTIONS.md. Half of each run's items have a correct cause and half a wrong one, so both
passes and fails appear. The true cause is never shown on the sheet.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

from ..golden.io import DEFAULT_DIR, load_cases, load_snapshot
from ..world.runbooks import RunbookIndex
from .items import build_item
from .rubrics import INSTRUCTIONS


def read_results(run_dir: Path) -> list[dict]:
    rows = [
        json.loads(x) for x in (run_dir / "results.jsonl").read_text().splitlines() if x.strip()
    ]
    return [r for r in rows if r["status"] == "ok" and r["repeat"] == 0]


def render_evidence(item: dict) -> str:
    if not item["evidence"]:
        return "(no evidence cited)"
    return "\n".join(
        f"[{e['source']} {e['ref']}] quote: {e['quote']}\n   record: {e['record'] or 'NOT FOUND'}"
        for e in item["evidence"]
    )


def render_steps(item: dict) -> str:
    if not item["next_steps"]:
        return "(no next steps)"
    return "\n".join(
        f"- {s['text']} (runbook {s['runbook_id']}: {(s['runbook'] or 'NOT FOUND').splitlines()[0]})"
        for s in item["next_steps"]
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", type=Path, required=True)
    ap.add_argument("--per-run", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out", type=Path, default=Path("evals/judge"))
    args = ap.parse_args()

    runbooks = RunbookIndex.load()
    cases = {c.incident_id: c for c in load_cases(args.golden_dir)}
    rng = random.Random(args.seed)
    items = []
    for run_dir in args.runs:
        rows = read_results(run_dir)
        right = [
            r
            for r in rows
            if r["report"]["cause_category"] == cases[r["incident_id"]].label.cause_category
        ]
        wrong = [r for r in rows if r not in right]
        rng.shuffle(right), rng.shuffle(wrong)
        half = args.per_run // 2
        take = right[:half] + wrong[:half]
        rest = [r for r in right[half:] + wrong[half:]]
        take += rest[: args.per_run - len(take)]
        for r in take:
            case = cases[r["incident_id"]]
            snap = load_snapshot(case, args.golden_dir)
            items.append(
                build_item(
                    f"{run_dir.name}:{r['incident_id']}",
                    run_dir.name,
                    r["incident_id"],
                    r["report"],
                    snap,
                    runbooks,
                )
            )
    rng.shuffle(items)  # label in random order: no run or architecture pattern

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "items.jsonl").write_text(
        "\n".join(json.dumps(i) for i in items) + "\n", encoding="utf-8"
    )
    (args.out / "INSTRUCTIONS.md").write_text(INSTRUCTIONS, encoding="utf-8")
    with (args.out / "human_labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "alert", "severity", "cause_claimed", "owning_team", "evidence", "next_steps",
                    "human_faithful", "human_next_steps_ok", "notes"])  # fmt: skip
        for i in items:
            a, c = i["alert"], i["claims"]
            alert_text = f"{a['service']}: {a['title']}. {a['description']}\n{a['attached_logs']}"
            w.writerow([i["item_id"], alert_text, c["severity"], c["cause_category"], c["owning_team"],
                        render_evidence(i), render_steps(i), "", "", ""])  # fmt: skip
    print(
        f"wrote {len(items)} items to {args.out}. Read INSTRUCTIONS.md, then fill human_labels.csv"
    )


if __name__ == "__main__":
    main()
