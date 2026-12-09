"""Error analysis for a finished run: per-case answers and confusion matrices. No API calls.

uv run python -m triage.harness.errors --run A-dev-20261205-141110
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from ..config import SETTINGS
from ..golden.io import DEFAULT_DIR, load_cases
from ..golden.models import GoldenCase
from .scorers import top3_runbooks
from ..schemas import TriageReport


def load_results(run_dir: Path) -> list[dict]:
    text = (Path(run_dir) / "results.jsonl").read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def build_rows(cases: dict[str, GoldenCase], results: list[dict]) -> list[dict]:
    rows = []
    for r in results:
        case = cases[r["incident_id"]]
        lab = case.label
        row = {
            "incident_id": case.incident_id, "repeat": r["repeat"], "tier": case.tier,
            "twist": case.twist or "", "variant": f"{lab.cause_category.value}/{case.variant}",
            "status": r["status"], "true_sev": lab.severity.value,
            "true_cause": lab.cause_category.value, "true_owner": lab.owning_team.value,
            "true_runbooks": list(lab.correct_runbook_ids),
            "pred_sev": None, "pred_cause": None, "pred_owner": None, "pred_runbooks": [],
            "confidence": None, "n_evidence": 0,
        }  # fmt: skip
        if r["status"] == "ok" and r["report"]:
            rep = TriageReport.model_validate(r["report"])
            row.update(
                pred_sev=rep.severity.value, pred_cause=rep.cause_category.value,
                pred_owner=rep.owning_team.value, pred_runbooks=top3_runbooks(rep),
                confidence=rep.confidence, n_evidence=len(rep.evidence),
            )  # fmt: skip
        row["sev_ok"] = row["pred_sev"] == row["true_sev"]
        row["cause_ok"] = row["pred_cause"] == row["true_cause"]
        row["owner_ok"] = row["pred_owner"] == row["true_owner"]
        row["rb_ok"] = bool(set(row["pred_runbooks"]) & set(row["true_runbooks"]))
        rows.append(row)
    return rows


def confusion(rows: list[dict], true_key: str, pred_key: str) -> dict[str, Counter]:
    out: dict[str, Counter] = {}
    for r in rows:
        out.setdefault(r[true_key], Counter())[r[pred_key] or "(failed)"] += 1
    return dict(sorted(out.items()))


def render_confusion(title: str, conf: dict[str, Counter]) -> list[str]:
    cols = sorted({p for c in conf.values() for p in c})
    lines = ["", f"## {title} (rows = truth, columns = prediction)", "",
             "| truth | " + " | ".join(cols) + " | n |", "|---|" + "---|" * (len(cols) + 1)]  # fmt: skip
    for truth, counts in conf.items():
        lines.append(f"| {truth} | " + " | ".join(str(counts.get(c, "")) for c in cols)
                     + f" | {sum(counts.values())} |")  # fmt: skip
    return lines


def render(rows: list[dict], run_id: str) -> str:
    n = len(rows)
    lines = [
        f"# Error analysis: {run_id} ({n} runs)",
        "",
        f"Correct: severity {sum(r['sev_ok'] for r in rows)}/{n}, cause {sum(r['cause_ok'] for r in rows)}/{n}, "
        f"owner {sum(r['owner_ok'] for r in rows)}/{n}, runbook in top 3 {sum(r['rb_ok'] for r in rows)}/{n}. "
        f"Reports citing no evidence: {sum(r['status'] == 'ok' and r['n_evidence'] == 0 for r in rows)}.",
        "",
        "## Per case (x = wrong)",
        "",
        "| case | tier | twist | truth | cause | owner | sev | runbooks | conf | cites |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    mark = lambda ok, pred: f"{pred or '-'}" + ("" if ok else " x")  # noqa: E731
    conf = lambda c: "-" if c is None else f"{c:.2f}"  # noqa: E731
    for r in rows:
        lines.append(
            f"| {r['incident_id']} | {r['tier']} | {r['twist']} | {r['variant']} | "
            f"{mark(r['cause_ok'], r['pred_cause'])} | {mark(r['owner_ok'], r['pred_owner'])} "
            f"(true {r['true_owner']}) | {mark(r['sev_ok'], r['pred_sev'])} (true {r['true_sev']}) | "
            f"{','.join(r['pred_runbooks']) or '-'}{'' if r['rb_ok'] else ' x'} "
            f"(true {','.join(r['true_runbooks'])}) | "
            f"{conf(r['confidence'])} | {r['n_evidence']} |"
        )
    lines += render_confusion("Cause", confusion(rows, "true_cause", "pred_cause"))
    lines += render_confusion("Owner", confusion(rows, "true_owner", "pred_owner"))
    lines += render_confusion("Severity", confusion(rows, "true_sev", "pred_sev"))
    wrong = Counter((r["true_cause"], r["pred_cause"]) for r in rows if not r["cause_ok"])
    lines += ["", "## Most common wrong causes (truth -> predicted)", ""]
    lines += [f"- {t} -> {p or '(failed)'}: {c}" for (t, p), c in wrong.most_common(8)]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="run id under runs/")
    ap.add_argument("--runs-dir", type=Path, default=SETTINGS.runs_dir)
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    args = ap.parse_args()
    run_dir = args.runs_dir / args.run
    cases = {c.incident_id: c for c in load_cases(args.golden_dir)}
    text = render(build_rows(cases, load_results(run_dir)), args.run)
    print(text)
    (run_dir / "errors.md").write_text(text, encoding="utf-8")
    print(f"written to {run_dir / 'errors.md'}")


if __name__ == "__main__":
    main()
