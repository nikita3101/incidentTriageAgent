# Eval harness (Step 3)

One command runs an architecture over the golden set, scores every run and writes a scorecard.

```bash
uv run python -m triage.harness.run --arch oracle   --split dev      # must score 100%
uv run python -m triage.harness.run --arch constant --split dev      # must match a hand count
uv run python -m triage.harness.run --arch random   --split dev      # floor
uv run python -m triage.harness.run --arch B --split heldout --final # checkpoint only
```
Real architectures (A, B, C) register in `build_architecture` in `harness/run.py` in later steps.
Held-out cases are scored only with `--final`; iterate on dev.

## The contract an architecture follows
```python
class Architecture(Protocol):
    name: str                       # "A", "oracle", ...
    trace_label: str                # "A" | "B" | "C" (value stored in the trace)
    allowed_tools: set[str] | None  # None = all seven tools
    uses_tools: bool                # False -> tool metrics shown as n/a
    def run(self, alert, toolbox, recorder) -> TriageReport | dict
```
It sees only the alert and a ToolBox (never the label or the snapshot). A crash, a timeout or an
invalid report is recorded and counted as wrong on every label metric.

## Output (`runs/<run_id>/`)
`config.json` (arch, split, repeats, git commit, models), `results.jsonl` (one row per case and repeat:
status, report, latency), `<case>.r<k>.jsonl` (trace), `scorecard.json`, `scorecard.md`.

## What is scored (all deterministic; LLM judges come in Step 9)
| Metric | Meaning |
|---|---|
| Severity within one / exact | exact match is the stricter one; always guessing P2 already scores 90% on within-one |
| Cause, owner | exact match |
| Runbook hit@3 | any correct runbook among the first 3 distinct runbook ids in `next_steps` |
| Evidence closure | share of milestones established, by replaying traced calls on the frozen snapshot |
| Cited evidence is real | each cited item must point at a real record and its quote must appear in it |
| Calls, redundant-call rate, forbidden attempts | from the trace (forbidden calls are refused, never executed) |
| Tokens, cost, latency | from the trace; cost is `None` (not 0) when a model has no price in `config.py` |

## Statistics
- Each case is run `--repeats` times; repeats are averaged inside a case so every case counts once.
- Intervals are 95% percentile bootstrap over cases (1,000 resamples, fixed seed).
- Verdict: ✓ lower bound clears the target, ✗ upper bound misses it, ~ interval straddles the target.
- With repeats, the scorecard also reports how often a case's repeats agree on the cause.

## Self-tests (in `tests/test_harness.py`)
- **oracle** returns the true label and makes the milestone calls: all metrics must be 100%.
- **constant** must reproduce a hand count of each metric.
- **random** must sit near the floor.
- crash, invalid report and timeout are recorded and counted wrong; held-out requires `--final`.

## Error analysis
```bash
uv run python -m triage.harness.errors --run <run_id>      # writes runs/<run_id>/errors.md
```
Reads a finished run (no API calls) and prints a per-case table (true versus predicted cause, owner,
severity, runbooks, confidence, number of citations), confusion matrices for cause, owner and
severity, and the most common wrong causes.

## Not yet built
Paired comparison between two runs and LLM-judge metrics.
