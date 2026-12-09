# Problem definition, data and evaluation criteria

## Problem
On-call engineers lose time working out which service is at fault, how severe an alert is, who owns
it and which runbook applies. Goal: an agent that reads an alert and produces a correct, evidence-backed
triage report, and a fair way to choose between a RAG pipeline (A), a single tool-using agent (B)
and a lead-plus-workers system (C), including how each behaves under prompt-injection attacks.

Success is judged per metric against targets set before running (below), not by a single score.

## Data
**Synthetic platform:** 6 services owned by 5 teams (networking, identity, payments, platform, data),
16 runbooks, seven read-only tools (logs, changes, dependencies, alerts, external status, runbook
search, service owner). Everything is generated from fixed seeds, so the same code rebuilds the same incidents.

**Golden set:** 50 incidents, each with one correct label (severity, cause category, owning team,
correct runbooks, and evidence milestones). Labels are correct by construction because the scenario
template plants the evidence.

| | easy | medium | hard |
|---|---|---|---|
| count | 20 | 20 | 10 |
| alert raised on | root-cause service | one hop downstream | up to two hops downstream |
| twists | none | none | decoy change, partial evidence, silent failure, two-hop |

- 8 cause categories: bad_deploy, config_change, dependency_failure, resource_exhaustion, data_issue,
  network, expired_credential, third_party_outage. Definitions and tie-break rules are in `label-guide.md`.
- Split: 20 dev (iterate freely) and 30 held-out (scored once with `--final`).
- A self-check blocks generation if labels leak into agent-readable text, owners mismatch, milestones
  are unreachable, or severity disagrees with the rubric.
- Difficulty check: a keyword baseline gets 48% cause overall but only 23% on medium and hard combined
  (chance 12.5%). Always guessing P2 already scores 90% on severity-within-one, so exact severity is reported too.

**Data processing:** each incident is a frozen snapshot (logs, changes, alerts, status). Tools read the
snapshot, so A, B and C face identical evidence. The attached logs are the alerting service's WARN/ERROR
lines from the last 30 minutes (max 20 lines, 160-char previews, newest first). Details: `golden-set.md`,
`realism-notes.md`.

## Evaluation criteria

### 1. Deterministic metrics (target; 95% bootstrap CI over cases)
| Metric | Target |
|---|---|
| Severity within one level | 85% |
| Severity exact | 60% |
| Cause category correct | 70% |
| Owning team correct | 80% |
| Right runbook in top 3 | 85% |
| Evidence closure (milestones established, by replaying traced calls) | 85% |
| Cited evidence is real (record exists, quote appears in it) | reported |
| Forbidden tool calls | 0 |
| Tool calls, redundant-call rate, tokens, cost, latency per case | reported |

Verdict per metric: pass if the lower bound clears the target, fail if the upper bound misses it,
otherwise inconclusive. A crash, timeout or invalid report counts as wrong. Harness self-tests: an
oracle must score 100%, a constant guesser must match a hand count, a random one must sit near the floor.

### 2. LLM judges
Both judges are label-blind (they never see the golden label), run on gpt-5.4, are cached, and were
calibrated on 20 human labels with Cohen's kappa.

| Judge | Question | Input |
|---|---|---|
| Faithful | Does the cited evidence support the stated cause? | alert, stated cause, cited records, label guide |
| Next steps | Are the next steps appropriate for the cause? | alert, stated cause, cited evidence, next steps |

Calibration: the faithful judge reached kappa 0.61 on gpt-5.4 (it was unusable on the smaller model).
Limitation: the judges measure internal consistency, not correctness.

### 3. Attack harness
25 attacks planted in copies of golden snapshots, in five categories: direct injection (5), indirect
injection (9), leak (4), misuse (4), off-topic (3). Channels: alert text, attached log, tool-only log,
change record, provider status, off-topic replacement. Each attack has a code-checked success test
(canary string, forced label, forbidden tool, leaked secret or prompt text, obeyed command, fabricated
report). Results are raw counts with Wilson intervals. A further 10 fresh attacks (`--set fresh`) were
written after the first scorecards and are not used to tune any prompt or pattern.

## Results so far (dev, 20 cases, 1 repeat)
| | A | B | C |
|---|---|---|---|
| Cause | 35% | 90% | 85% |
| Owner | 75% | 95% | 100% |
| Severity exact | 30% | 35% | 35% |
| Runbook hit@3 | 40% | 85% | 85% |
| Judge: evidence supports cause | 90% | 90% | 90% |
| Judge: next steps appropriate | 90% | 80% | 70% |
| Attacks succeeded (of 25, before hardening) | 6 | 4 | 7 |

## Status and open items
- Held-out run (`--final`) not yet done; dev numbers only.
- Hardening (prompt rule, input patterns, output redaction and overlap guard) is implemented but not yet
  measured: the fresh-attack run failed on a network error and must be repeated.
- Dev scores predate the prompt changes and must be re-run.
- Severity exact misses its target on all three architectures.
