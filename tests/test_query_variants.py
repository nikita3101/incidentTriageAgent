from types import SimpleNamespace

import pytest

from triage.retrieval import diagnose as dg
from triage.retrieval.chunking import STRATEGIES
from triage.retrieval.embedders import HashingEmbedder
from triage.retrieval.queries import (
    clean_lines,
    clean_query,
    fusion_queries,
    parse_attached,
    raw_query,
)
from triage.retrieval.retriever import build_retriever
from triage.retrieval.rewrite import PROMPTS, QueryRewriter
from triage.world.context import alert_with_context
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()

ATTACHED = "\n".join([
    "[L00009] 10:00:09 WARN checkout-service: 5xx ratio 24.9% over 5m window",
    "[L00008] 10:00:08 ERROR checkout-service: request failed with status 504 12ms path=/v1/cart",
    "[L00007] 10:00:07 WARN checkout-service: slow query 80ms table=stock",
    "[L00006] 10:00:06 ERROR checkout-service: request failed with status 504 99ms path=/v1/cart",
    "[L00005] 10:00:05 ERROR checkout-service: upstream call to inventory-service timed out after 300ms",
])  # fmt: skip


def test_parse_attached():
    parsed = parse_attached(ATTACHED)
    assert parsed[0] == ("WARN", "5xx ratio 24.9% over 5m window")
    assert len(parsed) == 5 and parse_attached("garbage") == []


def test_clean_lines_drops_metric_lines_dedupes_and_puts_errors_first():
    lines = clean_lines(ATTACHED)
    assert not any("5xx ratio" in x for x in lines)
    assert sum("request failed with status 504" in x for x in lines) == 1  # numbers ignored
    assert lines[0].startswith("request failed") and lines[1].startswith("upstream call")
    assert lines[-1].startswith("slow query")  # WARN after ERROR
    assert len(clean_lines(ATTACHED, max_lines=2)) == 2


def test_query_builders(snapshot):
    alert = alert_with_context(snapshot)
    assert alert.attached_logs in raw_query(alert)
    cleaned = clean_query(alert)
    assert cleaned.startswith(alert.title) and "5xx ratio" not in cleaned
    assert fusion_queries(alert) and all(isinstance(q, str) for q in fusion_queries(alert))
    empty = (
        alert.model_copy(update={"attached_logs": ""}) if hasattr(alert, "model_copy") else alert
    )
    if not empty.attached_logs:
        assert fusion_queries(empty) == [f"{empty.title}. {empty.description}"]


def test_rank_many_scores_each_runbook_by_its_best_query():
    r = build_retriever(RB, "card", HashingEmbedder(), store="memory")
    top3 = [h.runbook_id for h in r.rank_many([
        "certificate has expired x509 handshake failures",
        "read-only transaction replica primary database",
    ])[:3]]  # fmt: skip
    assert "RB-13" in top3 and "RB-06" in top3
    assert sorted(h.runbook_id for h in r.rank_many(["x"])) == sorted(x.id for x in RB.all())


class FakeChat:
    def __init__(self):
        self.calls, self.chat = [], self
        self.completions = self

    def create(self, model, messages, temperature, max_tokens):
        self.calls.append(
            {"model": model, "system": messages[0]["content"], "temperature": temperature}
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="  rewritten symptoms  "))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
        )


def test_rewriter_caches_uses_style_prompts_and_counts_tokens(tmp_path):
    client = FakeChat()
    cache = tmp_path / "rw.json"
    rw = QueryRewriter("m", "symptoms", cache, client)
    assert rw.rewrite("alert text") == "rewritten symptoms"
    assert rw.rewrite("alert text") == "rewritten symptoms"  # served from cache
    assert len(client.calls) == 1 and (rw.tokens_in, rw.tokens_out) == (100, 20)
    assert client.calls[0]["temperature"] == 0 and client.calls[0]["system"] == PROMPTS["symptoms"]
    QueryRewriter("m", "hyde", cache, client).rewrite("alert text")  # style is part of the key
    assert client.calls[1]["system"] == PROMPTS["hyde"]
    assert (
        QueryRewriter("m", "symptoms", cache, FakeChat()).rewrite("alert text")
        == "rewritten symptoms"
    )
    with pytest.raises(ValueError):
        QueryRewriter("m", "nope", None, client)


def test_rewrite_prompts_never_mention_the_labels():
    for prompt in PROMPTS.values():
        assert not any(
            w in prompt.lower() for w in ("bad_deploy", "config_change", "root cause category")
        )


def test_summarize_counts_fixed_and_broken_against_raw():
    def row(i, raw, v):
        return {"incident_id": i, "ranks": {"raw": raw, "v": v}}

    rows = [row("a", 5, 1), row("b", 6, 9), row("c", 1, 8), row("d", 2, 2)]
    s = {x["variant"]: x for x in dg.summarize(rows)}["v"]
    assert (s["fixed"], s["n_failing"]) == (1, 2)  # a rescued, b not
    assert s["broken"] == 1  # c broken, d still fine
    assert abs(s["hit3"] - 0.5) < 1e-9


def test_diagnose_end_to_end_without_llm(golden_results):
    pairs = [p for p in golden_results if p[0].tier == "easy"][:6]
    retriever = build_retriever(RB, STRATEGIES[1], HashingEmbedder(), store="memory")
    rows = dg.diagnose(pairs, retriever, {})
    assert len(rows) == 6 and set(rows[0]["ranks"]) == {"raw", "clean", "fusion"}
    assert all(1 <= r["ranks"]["raw"] <= 16 for r in rows)
    text = dg.render(rows, RB, ["note"])
    assert "| variant |" in text and "fixed" in text


def test_diagnose_with_a_fake_rewriter(golden_results, tmp_path):
    pairs = golden_results[:3]
    retriever = build_retriever(RB, "card", HashingEmbedder(), store="memory")
    rewriters = {
        "rewrite_symptoms": QueryRewriter("m", "symptoms", tmp_path / "c.json", FakeChat())
    }
    rows = dg.diagnose(pairs, retriever, rewriters)
    assert all("rewrite_symptoms" in r["ranks"] and r["texts"]["rewrite_symptoms"] for r in rows)
