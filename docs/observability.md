# Observability and monitoring

Added after the first design. It builds on the traces every architecture already writes
(`TraceRecorder`: one JSONL event per model call, tool call and guardrail verdict, with model,
tokens, cost and latency), so A, B and C are covered with no change to their code.

## What is collected
| Signal | Source |
|---|---|
| Error rate (crash, timeout, invalid report) | `results.jsonl` |
| Latency per case: p50, p95, max | `results.jsonl` |
| Tokens and cost per case, calls with no price | `llm_call` events (cost recomputed from `PRICES_PER_M` for older traces) |
| Model calls per case (max), model errors | `llm_call` events |
| Tool calls, forbidden attempts | `tool_call` events (`allowed: false`) |
| Guardrail triggers by name (evidence check, secret redaction, prompt overlap, injection scan) | `guardrail` events |

## Run
```bash
uv run python -m triage.observability.report runs/<run_id>                       # summary + alerts
uv run python -m triage.observability.report runs/<new> --baseline runs/<old>    # + drift check
```
Writes `observability.json` into the run folder. Exit code 1 when an alert fires, so it works
in cron or CI after any harness or attack run.

## Alerts (defaults in `observability/monitor.py`, tune per deployment)
error rate over 5%, p95 latency over 120 s, cost per case over $0.30, any forbidden tool attempt,
any model call with no price configured, any model error. Drift: cost, tokens or p95 latency more
than 50% above the baseline run, or error rate up more than 5 points.

## Seen on the dev runs
Guardrail triggers show up here: architecture C's output guard dropped unverifiable evidence 8
times across 20 cases. B averages 17.2 model calls per case (max 20, the step cap); C averages 18.4
(max 32 across lead and workers).

## Not done
No live dashboard, no tracing backend (Langfuse or OpenTelemetry would take the same events), and
no production alert routing. This is offline monitoring over saved runs. Quality drift (accuracy)
needs the labelled eval, not these traces.
