"""Compare the LLM judges with your labels.

    uv run python -m triage.judges.calibrate

Prints agreement and Cohen's kappa per judge, which way the judge errs (too lenient / too strict)
and every disagreement with the judge's reason. Rule of thumb: kappa >= 0.6 means usable;
below that, fix the rubric or prompt and re-run before trusting any judge score.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .agreement import agreement
from .judge import Judges

USABLE_KAPPA = 0.6


def _yn(v: str) -> bool | None:
    v = v.strip().lower()
    return True if v in ("y", "yes") else False if v in ("n", "no") else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=Path("evals/judge"))
    args = ap.parse_args()
    items = {
        json.loads(x)["item_id"]: json.loads(x)
        for x in (args.dir / "items.jsonl").read_text().splitlines()
        if x.strip()
    }
    with (args.dir / "human_labels.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    judges = Judges()
    lines = ["# Judge calibration", ""]
    for dim, col, fn in (("faithful", "human_faithful", judges.faithful),
                         ("next_steps", "human_next_steps_ok", judges.next_steps)):  # fmt: skip
        human, judged, diffs = [], [], []
        for r in rows:
            h = _yn(r[col])
            if h is None:
                continue
            out = fn(items[r["item_id"]])
            human.append(h)
            judged.append(out["verdict"] == "pass")
            if h != (out["verdict"] == "pass"):
                diffs.append((r["item_id"], h, out["verdict"], out["reason"], r["notes"]))
        if not human:
            lines += [f"## {dim}", "no human labels filled in yet", ""]
            continue
        a = agreement(human, judged)
        verdict = "USABLE" if a["kappa"] >= USABLE_KAPPA else "NOT USABLE YET"
        lines += [
            f"## {dim}: {verdict}",
            f"n={a['n']}  agreement={a['agree']:.0%}  kappa={a['kappa']:.2f}  "
            f"human pass rate={a['human_pass']:.0%}  judge pass rate={a['judge_pass']:.0%}",
            f"judge too lenient (human fail, judge pass): {a['fp']};  too strict (human pass, judge fail): {a['fn']}",
            "",
        ]
        for item_id, h, v, reason, note in diffs:
            lines.append(
                f"- {item_id}: human={'pass' if h else 'fail'} judge={v}. judge: {reason} | your note: {note or '-'}"
            )
        lines.append("")
    text = "\n".join(lines)
    (args.dir / "calibration.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
