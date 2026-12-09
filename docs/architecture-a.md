# Architecture A: vanilla RAG (Step 4b)

The baseline every other architecture has to beat. No tools, no planning, no query rewriting.

## Pipeline
1. **Query** = alert title and description + the attached logs (`retrieval.queries.raw_query`).
2. **Retrieve** the top 3 runbooks (`card` chunking, `text-embedding-3-small`, Qdrant embedded).
   Traced as `retrieve_runbooks` by the `retriever` agent.
3. **One structured LLM call** (`gpt-4.1-mini`, temperature 0, strict JSON schema).
4. **Validate** with the `TriageReport` pydantic model (including "P1/P2 need evidence"). An invalid
   reply gets **one repair attempt** with the error message; still invalid means the run is recorded
   as `invalid` and counted wrong. Each check is traced as an `output_guardrail` event.

## What the model sees
- **System prompt** (about 1,100 tokens): the six services with owner, criticality and dependencies
  (generated from the platform definition), the cause categories with the approved tie-break rules,
  the owning-team rule, the severity rubric, and the evidence and next-step rules.
- **User prompt** (about 1,300 tokens): the alert, the alerting service's WARN/ERROR lines from the
  last 30 minutes and its own deploys and config edits from the last 24 hours (both with ids so
  they can be cited), and the full text of the 3 retrieved runbooks.

The catalog and rubric are static knowledge a deployed assistant would have. Dynamic evidence
(other services' logs and changes, metric alerts, provider status) needs tools, which A does not have.

## What A cannot do (by design)
- See evidence older than 30 minutes, on another service (including changes made there), or absent
  from the alerting service's WARN/ERROR lines and own change list. About 44% of cases show their explicit evidence in the attached logs: all easy
  cases, 10% of medium and none of the hard ones.
- Verify its own citations. There is no citation guardrail, so the "cited evidence is real" metric
  shows how often it invents or misquotes. (Guardrails belong to architecture C.)

## Run
```bash
uv run python -m triage.harness.run --arch A --split dev --repeats 1
```
About 20 calls of roughly 2,300 tokens each, so a few cents. Add `--repeats 3` to measure
run-to-run variation. Tool metrics (closure, calls, redundancy) show n/a for A.
Fill `PRICES_PER_M` in `config.py` from the OpenAI pricing page to get cost; until then cost is
reported as unknown, never as zero.

## Context contract v2
After the first dev run, the alert context was extended (for every architecture, not only A) with
the alerting service's own recent changes. Reason: the first run scored 0 of 5 on bad_deploy and
config_change, whose decisive evidence is a change record, and paging systems commonly attach
recent deploys. The decision followed dev results, so the v1 and v2 numbers are recorded
separately. Held-out has not been used for any of these decisions.
