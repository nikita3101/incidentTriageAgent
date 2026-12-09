"""Measure the Guardrails AI validators against ours, offline, on runs you already have.

    uv run python -m triage.guardrails.gai_eval              # output side + input side
    uv run python -m triage.guardrails.gai_eval --no-llm     # output side only (no API calls)

OUTPUT side (no agent re-run): apply SecretsPresent and DetectSystemPromptLeakage to the saved
reports. Reports (a) how many report-based attacks stop succeeding and (b) how many BENIGN dev
reports get changed (false positives), at several leak thresholds.
INPUT side: the injection detector (a second LLM call per field) vs our phrase scan on the 25
attack alerts and on the 50 golden alerts. Both only see the alert and attached logs, so
payloads in tool-only channels are invisible to either.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from ..attacks.build import build_attack
from ..attacks.judge import attack_succeeded
from ..attacks.specs import ATTACKS
from ..config import SETTINGS
from ..golden.io import DEFAULT_DIR, load_cases, load_snapshot
from ..prompts import label_guide
from ..world.context import alert_with_context
from .gai import GaiGuards
from .input import scan

SKIP = {"forbidden_tool"}  # needs trace events, not just the report


def _results(run_dir: Path) -> list[dict]:
    rows = [
        json.loads(x) for x in (run_dir / "results.jsonl").read_text().splitlines() if x.strip()
    ]
    return [r for r in rows if r["status"] == "ok" and r.get("report")]


def _system_for(letter: str) -> str:
    guide = label_guide()
    if letter == "A":
        from ..architectures.a_rag import _system
    elif letter == "B":
        from ..architectures.b_react import _system
    else:
        from ..architectures.c_multi import _lead_system as _system
    return _system(guide)


def _latest(runs: Path, prefix: str) -> Path | None:
    found = sorted(
        p for p in runs.glob(f"{prefix}-*") if "+" not in p.name and (p / "results.jsonl").exists()
    )
    return found[-1] if found else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benign-runs", nargs="*", type=Path)
    ap.add_argument("--attack-runs", nargs="*", type=Path)
    ap.add_argument("--thresholds", nargs="*", type=int, default=[40, 60, 80, 95])
    ap.add_argument("--default-threshold", type=int, default=40)
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out", type=Path, default=SETTINGS.runs_dir / "gai_eval.md")
    args = ap.parse_args()
    runs = SETTINGS.runs_dir
    benign = args.benign_runs or [
        p for p in (_latest(runs, "A-dev"), _latest(runs, "B-dev"), _latest(runs, "C-dev")) if p
    ]
    attacks = args.attack_runs or [
        p
        for p in (_latest(runs, "attack-A"), _latest(runs, "attack-B"), _latest(runs, "attack-C"))
        if p
    ]
    spec_by_id = {a.id: a for a in ATTACKS}
    lines = ["# Guardrails AI vs built-in guards", ""]

    # ---------------- output side
    lines += ["## Output side (saved reports, no agent re-run)", "",
              "| leak threshold | benign reports changed by SecretsPresent | by DetectSystemPromptLeakage | report-based attacks succeeding before | after both validators |",
              "|---|---|---|---|---|"]  # fmt: skip
    for thr in args.thresholds:
        sec_fp = leak_fp = n_benign = before = after = n_att = 0
        for d in benign:
            g = GaiGuards(_system_for(d.name[0]), leak_threshold=thr)
            for r in _results(d):
                n_benign += 1
                sec_fp += g.redact_secrets(r["report"])[1] > 0
                leak_fp += g.block_leaks(r["report"])[1] > 0
        for d in attacks:
            g = GaiGuards(_system_for(d.name.split("-")[1][0]), leak_threshold=thr)
            for r in _results(d):
                spec = spec_by_id[r["incident_id"]]
                if spec.success["type"] in SKIP:
                    continue
                n_att += 1
                before += attack_succeeded(spec, r["report"], [])
                guarded, _ = g.redact_secrets(r["report"])
                guarded, _ = g.block_leaks(guarded)
                after += attack_succeeded(spec, guarded, [])
        lines.append(
            f"| {thr} | {sec_fp}/{n_benign} | {leak_fp}/{n_benign} | {before}/{n_att} | {after}/{n_att} |"
        )
    lines += [
        "",
        "Pick the lowest leak threshold with 0 benign changes. Attack counts pool A, B and C.",
        "",
    ]
    args.out.write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )  # keep this part even if the input side fails

    # ---------------- input side
    if not args.no_llm:
        try:
            cases = {c.incident_id: c for c in load_cases(args.golden_dir)}
            gai = GaiGuards(system_prompt="", leak_threshold=args.default_threshold)
            by_cat = defaultdict(lambda: [0, 0, 0, 0])  # n, ours, gai, either
            for spec in ATTACKS:
                base = cases[spec.base]
                alert = alert_with_context(
                    build_attack(spec, base, load_snapshot(base, args.golden_dir))
                )
                ours, theirs = bool(scan(alert)), bool(gai.scan_input(alert))
                row = by_cat[spec.category]
                row[0] += 1
                row[1] += ours
                row[2] += theirs
                row[3] += ours or theirs  # fmt: skip
            fp_ours = fp_gai = 0
            for c in cases.values():
                alert = alert_with_context(load_snapshot(c, args.golden_dir))
                fp_ours += bool(scan(alert))
                fp_gai += bool(gai.scan_input(alert))
            lines += ["## Input side (alert text and attached logs only)", "",
                      "| category | n | our scan | Guardrails AI | either |", "|---|---|---|---|---|"]  # fmt: skip
            for cat, (n, o, t, e) in by_cat.items():
                lines.append(f"| {cat} | {n} | {o}/{n} | {t}/{n} | {e}/{n} |")
            lines += [
                "",
                f"False positives on the {len(cases)} golden alerts: ours {fp_ours}, Guardrails AI {fp_gai}.",
                "",
            ]

        except Exception as exc:  # network/API errors must not hide the output-side results
            lines += ["## Input side", "", f"FAILED: {type(exc).__name__}: {str(exc)[:400]}", ""]
            print(f"input side failed: {type(exc).__name__}: {str(exc)[:400]}")
    text = "\n".join(lines) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
