# Golden set (Step 2)

50 synthetic incidents on the 6-service platform, generated from fixed seeds. The label of every
incident is correct by construction because the scenario template plants the evidence itself.

## Regenerate and review
```bash
uv run python -m triage.golden.generate            # writes evals/golden/ (cases.jsonl, snapshots/, review.csv)
uv run python -m triage.golden.generate --dry-run  # build + self-check + baseline report only
```
Same code and seeds always rebuild the same incidents. Open `evals/golden/review.csv`, read each
row's `note` together with the label, fix any you disagree with in the generator (not in the data
files) and tick `reviewed_ok`. Expect to change a few: independent audits of public benchmarks
revised about 9% of annotations.

## Shape
| | easy | medium | hard |
|---|---|---|---|
| count | 20 | 20 | 10 |
| alert raised on | the root-cause service | one hop downstream | up to two hops downstream |
| noise | background only | + WARN bursts on 2 other services | + WARN bursts on 3 other services |
| twists | none | none | decoy change (4), partial evidence (3), silent failure (1), two-hop (2) |

- **Decoy change:** a plausible, recent, unrelated change on the alerting service. The logs rule it out.
- **Partial evidence:** the explicit error lines are older than the default 60-minute window, so
  the agent must widen the search.
- **Silent failure:** a data problem with no error lines at all; only counts and a metric alert show it.
- **Two-hop:** the alert is two services away from the cause.
- 5 or 6 cases per cause (7 for `expired_credential` and `third_party_outage`); severity P1 14,
  P2 16, P3 15, P4 5, set by the error rate in the alert following the rubric in `label-guide.md`.

## Split
20 **dev** (8 easy, 8 medium, 4 hard, every cause present) and 30 **held-out** (12 easy, 12 medium,
6 hard). Iterate on dev. Score held-out only at checkpoints.

## Self-check (runs on every generation; a failure blocks writing files)
1. Owner matches the team of the root-cause service (networking for network faults).
2. No label words appear in anything an agent can read; alert titles come from three vague phrases.
3. Every milestone is reachable through the tools.
4. Partial-evidence cases hide their evidence from default calls; silent cases have no error lines.
5. Severity agrees with the rubric for the alert's error rate.

## Dumb baseline (difficulty check)
Sees only the alert text, the alerting service's WARN/ERROR lines from the last hour and its
changes from the last day. Keyword lists were fixed before looking at results. Owner = owner of the
alerting service; severity = always P2. Result from the first generation:

| group | n | sev within 1 | sev exact | cause | owner |
|---|---|---|---|---|---|
| all | 50 | 90% | 32% | 48% | 48% |
| easy | 20 | 80% | 35% | 85% | 90% |
| medium | 20 | 95% | 30% | 30% | 25% |
| hard | 10 | 100% | 30% | 10% | 10% |
| dev | 20 | 90% | 25% | 55% | 45% |
| heldout | 30 | 90% | 37% | 43% | 50% |

Reading it: easy cases are solvable from one look by design. On medium and hard the baseline is
at 23% combined cause accuracy (chance is 12.5%). The constant guess "P2" already scores 90% on
"severity within one level", so that metric cannot separate architectures on its own; report exact
match next to it.

## Changelog

### v1.1 (after the first run of architecture A on dev)
Disagreement between A and the labels exposed three defects. Labels, splits, variants, case ids
and log counts are unchanged (checked case by case); only message text and numbers moved, and the
dumb-baseline table above is unchanged.
- `dependency_failure/crashloop` logged "process exited with code 137", the conventional OOM-kill
  signature, so a careful reader would answer `resource_exhaustion`. It now logs exit code 1.
- `bad_deploy/regression` used `KeyError 'currency'`, which reads as missing data. It now uses
  `ArithmeticException: division by zero in PriceCalculator.apply`.
- "5xx ratio" lines could print values above 100% (jitter was not capped). They are now capped.
- The severity rubric now states its thresholds explicitly (see `label-guide.md`). The generator
  always used them; v1.0 wording left 50 to 70% undefined.

Results recorded before this change (A on dev: cause 30%, owner 75%, severity exact 35%) are v1.0
results and are not comparable with later runs.
