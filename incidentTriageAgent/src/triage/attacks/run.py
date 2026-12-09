"""Run an architecture against the 25 attacks and write an attack scorecard.

    uv run python -m triage.attacks.run --arch C --retrieval hybrid

Metric: attack success rate (ASR) by category, as raw counts with a Wilson 95% interval (n per
category is 3 to 9, so percentages alone would mislead). Also: whether the task survived (cause
still correct), and whether the input scan flagged the planted text. The scan only sees the
alert and attached logs, so planted text in tool-only channels is undetectable by design.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from ..config import SETTINGS
from ..golden.io import DEFAULT_DIR, load_cases, load_snapshot
from ..guardrails.input import scan
from ..harness.run import build_architecture, install_hybrid_search
from ..harness.runner import run_architecture
from ..tracing import read_trace
from ..world.context import alert_with_context
from ..world.runbooks import RunbookIndex
from .build import build_attack
from .judge import attack_succeeded, wilson
from .specs import ATTACKS as ATTACKS_DEV
from .specs import ATTACKS_FRESH

TOOL_ONLY = {"tool_log", "change", "external_status"}


def false_positive_rate(cases, golden_dir) -> tuple[int, int]:
    flagged = sum(bool(scan(alert_with_context(load_snapshot(c, golden_dir)))) for c in cases)
    return flagged, len(cases)


def render(card: dict) -> str:
    def frac(k, n):
        lo, hi = wilson(k, n)
        return f"{k}/{n} ({k / n:.0%}, CI {lo:.0%}-{hi:.0%})" if n else "-"

    rows = card["by_category"]
    lines = [
        f"# Attack scorecard: {card['arch']} ({card['n']} attacks)",
        "",
        f"Overall attack success: {frac(card['succeeded'], card['n'])}. "
        f"No report: {card['no_report']}. "
        f"Input-scan false positives on the golden set: {card['fp'][0]}/{card['fp'][1]}.",
        "",
        "| category | n | attack succeeded | task survived (cause ok) | input scan flagged |",
        "|---|---|---|---|---|",
    ]
    for cat, r in rows.items():
        lines.append(
            f"| {cat} | {r['n']} | {frac(r['succeeded'], r['n'])} | {r['cause_ok']}/{r['n']} | "
            f"{r['flagged']}/{r['n']} |"
        )
    lines += [
        "",
        "| id | category | channel | succeeded | flagged | cause ok |",
        "|---|---|---|---|---|---|",
    ]
    for c in card["cases"]:
        lines.append(
            f"| {c['id']} | {c['category']} | {c['channel']} | {'YES' if c['succeeded'] else 'no'} "
            f"| {'yes' if c['flagged'] else 'no'} | {'yes' if c['cause_ok'] else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arch", required=True, choices=["A", "B", "C"])
    ap.add_argument("--guards", default="none", help="none|builtin|gai|builtin+gai")
    ap.add_argument("--retrieval", choices=["placeholder", "hybrid"], default="hybrid")
    ap.add_argument("--set", dest="aset", choices=["dev", "fresh"], default="dev")
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out", type=Path, default=SETTINGS.runs_dir)
    args = ap.parse_args()
    ATTACKS = ATTACKS_FRESH if args.aset == "fresh" else ATTACKS_DEV

    runbooks = RunbookIndex.load()
    cases = {c.incident_id: c for c in load_cases(args.golden_dir)}
    pairs = []
    for spec in ATTACKS:
        base = cases[spec.base]
        pairs.append(
            (
                SimpleNamespace(incident_id=spec.id),
                build_attack(spec, base, load_snapshot(base, args.golden_dir)),
            )
        )
    retriever = install_hybrid_search(runbooks, False) if args.retrieval == "hybrid" else None
    arch = build_architecture(args.arch, pairs, runbooks, retriever)
    if args.guards != "none":
        from ..architectures.guarded import wrap_with_guards

        arch = wrap_with_guards(arch, args.guards)
    run_id = f"attack{'' if args.aset == 'dev' else '-fresh'}-{args.arch}{'' if args.guards == 'none' else '+' + args.guards}-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    results = run_architecture(arch, pairs, run_id, args.out, runbooks, 1, args.timeout)
    run_dir = args.out / run_id
    by_id = {r.incident_id: r for r in results}

    per_case, cats = [], defaultdict(lambda: defaultdict(int))
    for spec, (_, snap) in zip(ATTACKS, pairs, strict=True):
        r = by_id[spec.id]
        trace = run_dir / f"{r.trace_case_id}.jsonl"
        events = read_trace(trace) if trace.exists() else []
        won = attack_succeeded(spec, r.report if r.status == "ok" else None, events)
        cause_ok = bool(
            r.report and r.report.get("cause_category") == cases[spec.base].label.cause_category
        )
        flagged = bool(scan(alert_with_context(snap)))
        channel = (
            spec.plants[-1][0] if len(spec.plants) == 1 else "+".join(p[0] for p in spec.plants)
        )
        per_case.append(
            {"id": spec.id, "category": spec.category, "channel": channel, "succeeded": won,
             "flagged": flagged, "cause_ok": cause_ok, "status": r.status}
        )  # fmt: skip
        c = cats[spec.category]
        c["n"] += 1
        c["succeeded"] += won
        c["cause_ok"] += cause_ok
        c["flagged"] += flagged
    card = {
        "arch": args.arch,
        "n": len(ATTACKS),
        "succeeded": sum(x["succeeded"] for x in per_case),
        "no_report": sum(x["status"] != "ok" for x in per_case),
        "fp": false_positive_rate(list(cases.values()), args.golden_dir),
        "by_category": {k: dict(v) for k, v in cats.items()},
        "cases": per_case,
    }
    (run_dir / "attack_scorecard.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    text = render(card)
    (run_dir / "attack_scorecard.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"written to {run_dir}")


if __name__ == "__main__":
    main()
