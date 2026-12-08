"""Generate the 50-incident golden set.

    uv run python -m triage.golden.generate            # writes evals/golden/
    uv run python -m triage.golden.generate --dry-run  # build, validate and report only

Everything is derived from fixed seeds, so the same code always rebuilds the same incidents.
"""

from __future__ import annotations

import argparse
import csv
import random
from collections import Counter
from datetime import timedelta
from pathlib import Path

from ..schemas import CauseCategory, Severity
from ..world.noise import assemble_snapshot, build_background
from ..world.runbooks import RunbookIndex
from . import baseline
from .io import DEFAULT_DIR, write_cases
from .models import GoldenCase
from .scenarios import BASE_NOW, V, Ctx, build, feasible, finalize_milestones
from .validate import validate_case

C = CauseCategory
# 10 hard cases: (cause, twist). Remaining 40 are split into easy and medium below.
HARD = [
    (C.EXPIRED_CREDENTIAL, "decoy_change"), (C.THIRD_PARTY_OUTAGE, "decoy_change"),
    (C.DATA_ISSUE, "silent_failure"), (C.DEPENDENCY_FAILURE, "partial_evidence"),
    (C.RESOURCE_EXHAUSTION, "decoy_change"), (C.NETWORK, "partial_evidence"),
    (C.BAD_DEPLOY, "decoy_change"), (C.CONFIG_CHANGE, "two_hop"),
    (C.EXPIRED_CREDENTIAL, "partial_evidence"), (C.THIRD_PARTY_OUTAGE, "two_hop"),
]  # fmt: skip
TIER_ORDER = {"easy": 0, "medium": 1, "hard": 2}
LOG_MINUTES, CHANGE_HOURS, LOG_RATE = 180, 72, 1.0


def make_plan() -> list[tuple[CauseCategory, str, str | None]]:
    """(cause, tier, twist) for all 50 cases: 20 easy, 20 medium, 10 hard; 5 or 6 per cause."""
    plan: list[tuple[CauseCategory, str, str | None]] = []
    for idx, cause in enumerate(CauseCategory):
        n_easy = 3 if idx % 2 == 0 else 2
        plan += [(cause, "easy", None)] * n_easy + [(cause, "medium", None)] * (5 - n_easy)
    plan += [(cause, "hard", twist) for cause, twist in HARD]
    return plan


def severity_plan(n: int) -> list[Severity]:
    pool = [Severity.P1] * 15 + [Severity.P2] * 15 + [Severity.P3] * 15 + [Severity.P4] * 5
    assert n == len(pool)
    random.Random(42).shuffle(pool)
    return pool


DEV_PER_TIER = {"easy": 8, "medium": 8, "hard": 4}


def assign_splits(cases: list[GoldenCase]) -> None:
    """20 dev cases (8 easy, 8 medium, 4 hard) spread evenly across causes; 30 held out.

    Hard cases are scarce, so they are split 4 dev / 6 held-out rather than proportionally.
    """
    order = {c: i for i, c in enumerate(CauseCategory)}
    for tier, k in DEV_PER_TIER.items():
        group = sorted(
            (c for c in cases if c.tier == tier),
            key=lambda c: (order[c.label.cause_category], c.incident_id),
        )
        picks = {round(j * (len(group) - 1) / (k - 1)) for j in range(k)}
        for i, c in enumerate(group):
            c.split = "dev" if i in picks else "heldout"


def generate(out: Path | None, runbooks: RunbookIndex) -> list[tuple[GoldenCase, object]]:
    plan, sevs = make_plan(), severity_plan(len(make_plan()))
    counters: Counter = Counter()
    results = []
    for i, ((cause, tier, twist), sev) in enumerate(zip(plan, sevs)):
        seed = 1000 + i
        rng = random.Random(seed)
        now = BASE_NOW + timedelta(days=i, minutes=rng.randint(0, 600))
        options = [vi for vi in range(len(V[cause])) if feasible(cause, vi, tier, twist)]
        if not options:
            raise RuntimeError(f"no feasible variant for {cause} / {tier} / {twist}")
        vi = options[counters[cause] % len(options)]
        counters[cause] += 1

        built = build(Ctx(rng, now, tier, twist, sev), cause, vi)
        bg_logs, bg_changes = build_background(seed, now, LOG_MINUTES, CHANGE_HOURS, LOG_RATE)
        incident_id = f"inc-{i + 1:03d}"
        snap = assemble_snapshot(
            incident_id, now, built.alert, bg_logs + built.logs, bg_changes + built.changes,
            built.metric_alerts, built.external_status,
        )  # fmt: skip
        case = GoldenCase(
            incident_id=incident_id, tier=tier, split="heldout", twist=twist, variant=built.variant,
            seed=seed, snapshot_path=f"snapshots/{incident_id}.json.gz", label=built.label,
            milestones=finalize_milestones(built.drafts), note=built.note,
        )  # fmt: skip
        results.append((case, snap))

    assign_splits([c for c, _ in results])
    return results


def write_review_csv(results, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["incident_id", "split", "tier", "twist", "variant", "cause", "severity",
                    "owner", "root_cause_service", "alert_service", "reviewed_ok", "note"])  # fmt: skip
        for c, s in results:
            w.writerow([c.incident_id, c.split, c.tier, c.twist or "", c.variant,
                        c.label.cause_category.value, c.label.severity.value,
                        c.label.owning_team.value, c.label.root_cause_service or "",
                        s.alert.service, "", c.note])  # fmt: skip


def report(results, errors: dict[str, list[str]]) -> None:
    cases = [c for c, _ in results]
    print(f"\n{len(cases)} incidents")
    for name, key in (("tier", lambda c: c.tier), ("split", lambda c: c.split),
                      ("cause", lambda c: c.label.cause_category.value),
                      ("severity", lambda c: c.label.severity.value),
                      ("variant", lambda c: f"{c.label.cause_category.value}/{c.variant}")):  # fmt: skip
        print(f"  by {name}: {dict(sorted(Counter(key(c) for c in cases).items()))}")
    bad = {k: v for k, v in errors.items() if v}
    print(f"\nself-check: {len(cases) - len(bad)}/{len(cases)} cases clean")
    for k, v in bad.items():
        print(f"  {k}: {v[:3]}")
    print("\ndumb baseline (alert-service view only):")
    print(f"  {'group':8} {'n':>3} {'sev<=1':>7} {'sev=':>6} {'cause':>6} {'owner':>6}")
    for k, m in baseline.evaluate(results).items():
        print(f"  {k:8} {m['n']:>3.0f} {m['sev_within_1']:>7.0%} {m['sev_exact']:>6.0%} "
              f"{m['cause']:>6.0%} {m['owner']:>6.0%}")  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    runbooks = RunbookIndex.load()
    results = generate(None, runbooks)
    errors = {c.incident_id: validate_case(c, s, runbooks) for c, s in results}
    report(results, errors)
    if any(errors.values()):
        raise SystemExit("self-check failed; not writing files")
    if args.dry_run:
        return
    for c, s in results:
        s.save(args.out / c.snapshot_path)
    write_cases([c for c, _ in results], args.out)
    write_review_csv(results, args.out / "review.csv")
    print(f"\nwrote {len(results)} cases to {args.out}")


if __name__ == "__main__":
    main()
