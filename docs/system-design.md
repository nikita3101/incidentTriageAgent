# System design

An agent takes a production alert and returns a structured triage report. Three architectures
(A, B, C) solve the same task against the same frozen evidence so they can be compared on
accuracy, cost, latency and robustness to attack.

## Task contract
- **Input:** an alert (title, description, attached WARN/ERROR logs, newest first) and, for B and C, seven read-only tools.
- **Output (`TriageReport`, Pydantic):** `severity` P1-P4, `cause_category` (8 values), `owning_team`,
  `evidence[]` (source, ref, verbatim quote), `next_steps[]` (runbook ids), `confidence`.
- **Rules enforced in code:** an evidence quote must appear in the record it cites; P1/P2 need at
  least one verifiable evidence item.

## Architectures

| | A: RAG | B: single ReAct agent | C: lead + workers |
|---|---|---|---|
| Flow | retrieve once, one JSON call | tool loop, ends with `submit_report` | lead delegates, then submits |
| Model | gpt-4.1-mini | gpt-4.1 | lead gpt-4.1, workers gpt-4.1-mini |
| Tools | none | all 7 | lead: `search_runbooks`, `get_service_owner`; workers: logs/alerts and changes/deps/status |
| Step limits | 1 call | 20 (nudges after calls 6, 10, 15; forced submit at cap) | lead 10 (nudges 5, 8), workers 6 |
| Framework | raw `openai` SDK | LangGraph `StateGraph` + `ChatOpenAI.bind_tools` | same as B |
| Guards | optional (`--guards`) | optional (`--guards`) | built in: input guard, output guard |

Shared code: `ToolBox` (schema-checked arguments, per-agent allowlist, forbidden-tool flag),
`TraceRecorder` (JSONL events: `llm_call`, `tool_call`, `guardrail`, `final_report`, with tokens,
cost and latency), `prompts.py` (label guide, service owners, untrusted-data rule), `loop.run_loop`
(shared loop for B and C).

### Diagrams (Mermaid; render on GitHub)

**A: RAG pipeline.** No tools, no loop.
```mermaid
flowchart LR
    I[Alert + logs] --> R[Hybrid search<br/>BM25 + dense, RRF]
    Q[(Qdrant<br/>card chunks)] --> R
    R --> L[gpt-4.1-mini<br/>one JSON call]
    P[Prompt<br/>guide + owners + rules] --> L
    L --> O[TriageReport<br/>schema-checked]
```

**B: single ReAct agent.** LangGraph runs the loop; `ToolBox` guards every tool call.
```mermaid
flowchart LR
    I[Alert + logs] --> AG[Agent loop<br/>gpt-4.1, LangGraph]
    AG <--> TB[ToolBox<br/>schema, allowlist, trace]
    TB --> T[7 read-only tools<br/>logs, changes, deps, alerts,<br/>status, runbooks, owner]
    N[Nudges after calls 6, 10, 15] -.-> AG
    CAP[Step cap 20<br/>forces submit_report] -.-> AG
    AG --> S[submit_report<br/>TriageReport]
```

**C: lead agent with workers.** Guards on both ends.
```mermaid
flowchart LR
    I[Alert + logs] --> IG[Input guard<br/>flags injection text]
    IG --> LD[Lead agent<br/>gpt-4.1, 10 steps]
    LD -->|delegate| W1[Log analyst<br/>gpt-4.1-mini, 6 steps]
    LD -->|delegate| W2[Change analyst<br/>gpt-4.1-mini, 6 steps]
    LD --> LT[Lead tools<br/>search_runbooks, get_service_owner]
    W1 --> TB[ToolBox<br/>per-agent allowlist, traced]
    W2 --> TB
    W1 -->|findings| LD
    W2 -->|findings| LD
    LD --> OG[Output guard<br/>evidence, redact, leak check]
    OG --> O[TriageReport]
```

**Evaluation flow.** Every architecture is scored the same way.
```mermaid
flowchart LR
    G[Golden set<br/>50 incidents, frozen snapshots] --> AR[Architecture A, B or C]
    AR --> TR[JSONL traces<br/>tokens, cost, latency, tools]
    AR --> RP[TriageReport]
    RP --> SC[Deterministic scorers<br/>+ bootstrap CIs]
    TR --> SC
    TR --> OB[Observability report<br/>alerts, drift]
    RP --> J[LLM judges<br/>faithful, next steps]
    AT[25 + 10 attacks] --> AR
    AT --> AS[Attack scorecard<br/>Wilson CIs]
    RP --> AS
```

**Why nudges:** B must call a tool every turn and never chooses to stop, so without nudges it
explores until the cap (19 of 20 dev runs hit it). A nudge restates the budget and asks the model
to submit once it can cite evidence. The thresholds were set empirically; the effect is modest
(12 of 20 runs still hit the cap after the extra nudge at 6).

## Retrieval (A, and `search_runbooks` for B and C)
```mermaid
flowchart LR
    RB[16 runbook cards] --> CH[Card chunks]
    CH --> EM[text-embedding-3-small] --> QD[(Qdrant, embedded)]
    CH --> BM[BM25 index]
    QU[Query: alert + logs] --> DS[Dense search]
    QU --> LS[BM25 search]
    QD --> DS
    BM --> LS
    DS --> RRF[Reciprocal rank fusion]
    LS --> RRF
    RRF --> TOP[Top runbooks<br/>by best chunk]
```
- **Corpus:** 16 runbook cards.
- **Chunking:** one chunk per card (title, when to use, symptoms). Compared against whole-document and per-section chunking.
- **Embeddings:** `text-embedding-3-small`, cached on disk. **Vector store:** Qdrant, embedded mode.
- **Lexical:** BM25 over the same chunks. **Fusion:** reciprocal rank fusion of dense and BM25 rankings.
- **Query:** alert plus attached logs (the alert alone is much weaker).
- **Reranker:** tried, no gain, dropped.
- **Metrics:** hit@k = share of cases where a correct runbook is in the top k distinct runbooks;
  MRR = mean of 1/rank of the first correct runbook.

| Dev, card chunks, alert+logs | hit@3 | MRR |
|---|---|---|
| dense | 50% | 0.52 |
| BM25 | 60% | 0.44 |
| hybrid (used) | 65% | 0.54 |
| hybrid + rerank | 65% | 0.55 |

## Guardrails
| Layer | What it does | Where |
|---|---|---|
| Input scan | regex patterns for injection-style text; flags and adds a notice, never blocks; 0 false positives on the 50 golden alerts | `guardrails/input.py` |
| Untrusted-data prompt rule | text in alerts, logs, changes, status pages, tool results and worker output cannot set severity, cause, team or wording | `prompts.py` (`UNTRUSTED_RULE`) |
| Output guard | drops unverifiable evidence, downgrades P1/P2 with none, redacts secrets, blocks text sharing an 8-word run with the system prompt | `guardrails/output.py`, `redact.py`, `overlap.py` |
| Guardrails AI (optional) | Hub validators as an adapter; measured, did not stop any attack | `guardrails/gai.py` |

Known limits: the overlap check misses paraphrases; the input scan misses phrasing it has no pattern for.

## Observability and monitoring
All architectures write the same JSONL traces. `triage.observability.report` turns a run into error rate,
latency percentiles, tokens, cost, model and tool calls, forbidden attempts and guardrail triggers,
checks them against thresholds and against a baseline run for drift, and exits non-zero on an alert.
Details and limits in `observability.md`.

## Evaluation (summary; details in `problem-and-eval.md`)
Deterministic scorers with bootstrap intervals, two calibrated LLM judges, and a 25-attack harness
(plus a 10-attack fresh set kept out of tuning).

## Cost, latency, tradeoffs (dev, 20 cases, 1 repeat)

| | A | B | C |
|---|---|---|---|
| Cause correct (target 70%) | 35% | 90% | 85% |
| Owner correct (target 80%) | 75% | 95% | 100% |
| Severity exact (target 60%) | 30% | 35% | 35% |
| Runbook hit@3 (target 85%) | 40% | 85% | 85% |
| Tokens per case | 3.3k | 99k | 43k |
| Cost per case* | $0.0017 | $0.20 | $0.051 |
| Latency per case | 5.7 s | 43.6 s | 58.6 s |
| Attacks succeeded (of 25) | 6 | 4 | 7 |

*Computed from trace tokens and `PRICES_PER_M` in `config.py`.

How the choice is made: targets are fixed first and a metric passes only when the whole 95%
interval clears it. A is the cheapest but misses cause and runbook targets. B and C tie on accuracy;
C is about 4x cheaper and uses less than half the tokens, B is about 35% faster and scored higher on
the next-steps judge (80% vs 70%, intervals overlap). Attack counts do not separate the three.
Provisional pick: C when cost matters, B when latency or simplicity matters. Final pick follows the
held-out run.

## Limitations
- Dev results are 20 cases with one repeat; intervals are wide.
- Severity exact misses its target on all three architectures.
- Judges check internal consistency, not correctness (A scores 90% on both judges with 35% cause accuracy).
- The platform and incidents are synthetic; results may not transfer to real incidents.
- gpt-4.1 and gpt-4.1-mini shut down on 2027-01-14.
