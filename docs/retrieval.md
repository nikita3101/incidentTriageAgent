# Retrieval layer (Step 4a)

Vector search over the runbooks, plus a retrieval-only experiment to choose chunking and query
construction before architecture A is built (Step 4b).

## Pieces
| Module | Role |
|---|---|
| `world/context.py` | `alert_with_context(snapshot)`: the alert plus attached logs (alerting service, WARN/ERROR, last 30 min, max 20 lines, 160-char previews, newest first, with log ids). Used for every architecture. |
| `retrieval/chunking.py` | `whole`, `card` (title + When to use + Symptoms), `section` (one chunk per section) |
| `retrieval/embedders.py` | `OpenAIEmbedder` (disk cache under `runs/cache/`, tracks billed tokens), `HashingEmbedder` (tests) |
| `retrieval/store.py` | `QdrantStore` (embedded local mode; in-memory or on disk), `InMemoryStore` (tests). Payload: runbook id, title, section; never the cause |
| `retrieval/retriever.py` | embed query, search chunks, aggregate to runbooks by best chunk score |
| `retrieval/experiment.py` | hit@1, hit@3, MRR by tier for each chunking x query |

The harness now hands every architecture `alert_with_context(snapshot)`, so A, B and C see the same
alert text and attached logs.

## Run
```bash
uv add qdrant-client                                   # once
uv run python -m triage.retrieval.experiment --embedder hashing --store memory   # plumbing check, no key
uv run python -m triage.retrieval.experiment --embedder openai                   # real numbers (dev)
```
Reruns are free: embeddings are cached by (model, text). Output goes to `runs/retrieval/`.
Held-out is refused without `--final`.

## Reading the results
- Dev has 20 cases (8 easy, 8 medium, 4 hard). One case is 5 points overall and 12 to 25 points in a
  tier, so treat differences under about 15 points as noise and prefer the choice with a prior reason.
- The lexical placeholder rows are context only. I wrote both the runbooks and the log templates,
  so their vocabulary overlaps more than in real data; this flatters lexical search.
- A cannot see evidence older than 30 minutes (partial-evidence cases) or absent from the alerting
  service's WARN/ERROR lines (silent failures, causes upstream). Its hard-tier retrieval ceiling is
  low by design; that gap is what B and C exist to close.

## Not in this step
Hybrid BM25 + dense with RRF and a cross-encoder reranker (Step 5), query rewriting, and the
`search_runbooks` tool still uses the token-overlap placeholder until Step 5.

## Diagnosing failures: cleaned logs, per-line fusion, query rewriting
```bash
uv run python -m triage.retrieval.diagnose --tier easy      # the easy cases that should be solvable
uv run python -m triage.retrieval.diagnose                  # all dev cases (use this to check regressions)
uv run python -m triage.retrieval.diagnose --no-llm         # skip the LLM variants (no rewrite cost)
```
Variants, each run on every selected case (not only the failures) and compared with the raw query:
| Variant | What it does |
|---|---|
| raw | alert text + all attached logs in one query (the Step 4a baseline) |
| clean | alert text + distinct log messages: ERROR first, repeats collapsed, "5xx ratio" lines dropped |
| fusion | one query per distinct log line; a runbook scores by its best line |
| rewrite_symptoms | `gpt-4.1-mini` restates the alert and logs as a short symptom description |
| rewrite_hyde | `gpt-4.1-mini` writes the "When to use / Symptoms" of the runbook that would apply (HyDE) |

The report shows hit@1, hit@3, MRR, how many raw failures each variant fixes and how many passing
cases it breaks, a per-case rank table, and for every failing case the top-3 runbooks and the
rewrite text. Rewrites are cached in `runs/cache/rewrites.json`, so reruns are free and identical.
The rewriter sees only what the retriever sees (alert and attached logs), never the label.
