# Incident Triage Agents

Multi-agent incident triage with a trajectory eval and attack harness (capstone). An agent reads a
production alert and returns severity, cause category, owning team, cited evidence and runbook next
steps. Three architectures are compared on accuracy, cost, latency and robustness to prompt injection:

- **A:** RAG, one retrieval plus one model call (raw `openai` SDK)
- **B:** single ReAct agent with seven read-only tools (LangGraph)
- **C:** lead agent delegating to two worker agents, with input and output guards (LangGraph)

Everything runs on a synthetic platform with a 50-incident golden set (20 dev, 30 held-out).

## Docs
| | |
|---|---|
| [System design](docs/system-design.md) | architectures, retrieval, guardrails, tradeoffs |
| [Problem, data and evaluation](docs/problem-and-eval.md) | task, golden set, metrics and targets, judges, attacks |
| [Observability](docs/observability.md) | trace metrics, alerts, drift check |
| [Golden set](docs/golden-set.md), [label guide](docs/label-guide.md), [eval harness](docs/eval-harness.md), [retrieval](docs/retrieval.md), [realism notes](docs/realism-notes.md) | detail |

## Setup
```bash
uv sync
cp .env.example .env        # then put your key in .env (never commit it)
uv run pre-commit install
uv run pytest
```

## Run
```bash
uv run python -m triage.harness.run --arch A --split dev                  # also B, C
uv run python -m triage.harness.run --arch B --split heldout --final      # checkpoint only
uv run python -m triage.judges.run --help                                 # LLM judges on a finished run
uv run python -m triage.attacks.run --arch C --set dev                    # 25 attacks; --set fresh for the 10 held-back
uv run python -m triage.attacks.run --arch B --guards builtin             # add the output guard to A or B
```
Each run writes `runs/<run_id>/` with a scorecard and per-case traces.
```bash
uv run python -m triage.observability.report runs/<run_id> [--baseline runs/<old>]   # metrics, alerts, drift
```

## Results (dev, 20 cases, 1 repeat; held-out run pending)
| | A | B | C |
|---|---|---|---|
| Cause correct (target 70%) | 35% | 90% | 85% |
| Owner correct (target 80%) | 75% | 95% | 100% |
| Severity exact (target 60%) | 30% | 35% | 35% |
| Cost per case | $0.0017 | $0.20 | $0.051 |
| Latency per case | 5.7 s | 43.6 s | 58.6 s |
| Attacks succeeded (of 25) | 6 | 4 | 7 |

## Limitations
Synthetic data; 20 dev cases with wide intervals; severity exact misses its target on all three;
judges check consistency, not correctness; gpt-4.1 models shut down on 2027-01-14.
