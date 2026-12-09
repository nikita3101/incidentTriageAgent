import json
from types import SimpleNamespace

from triage.retrieval.bm25 import BM25, rrf
from triage.retrieval.embedders import HashingEmbedder
from triage.retrieval.rerank import LLMReranker
from triage.retrieval.retriever import build_hybrid
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()


def test_bm25_prefers_exact_terms():
    docs = ["tls handshake x509 certificate expired", "connection pool exhausted", "dns lookup"]
    s = BM25(docs).scores("x509 certificate")
    assert s.index(max(s)) == 0 and s[1] == 0 == s[2]


def test_rrf_rewards_agreement_and_breaks_ties_on_id():
    fused = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert [r for r, _ in fused][:2] == ["a", "b"]  # equal score -> id order
    assert {r for r, _ in fused} == {"a", "b", "c", "d"}


def test_hybrid_ranks_every_runbook_once():
    hy = build_hybrid(RB, "card", HashingEmbedder())
    ranked = [h.runbook_id for h in hy.rank("tls handshake failure certificate has expired")]
    assert sorted(ranked) == sorted(r.id for r in RB.all())
    assert "RB-13" in ranked[:3]


def _client(content):
    msg = SimpleNamespace(content=content)
    c = SimpleNamespace(calls=0)

    def create(**kw):
        c.calls += 1
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    c.chat = SimpleNamespace(completions=SimpleNamespace(create=create))
    return c


def test_reranker_reorders_ignores_unknown_ids_and_caches(tmp_path):
    cands = [("RB-01", "x"), ("RB-02", "y"), ("RB-03", "z")]
    cl = _client(json.dumps({"ranking": ["RB-03", "RB-99", "RB-03"]}))
    rr = LLMReranker(cl, "m", tmp_path / "c.json")
    assert rr.rerank("q", cands) == ["RB-03", "RB-01", "RB-02"]  # never drops a candidate
    rr2 = LLMReranker(cl, "m", tmp_path / "c.json")
    assert rr2.rerank("q", cands)[0] == "RB-03" and cl.calls == 1  # second run hits the cache


def test_reranker_falls_back_to_fused_order_on_bad_output(tmp_path):
    cands = [("RB-01", "x"), ("RB-02", "y")]
    rr = LLMReranker(_client("not json"), "m", tmp_path / "c.json")
    assert rr.rerank("q", cands) == ["RB-01", "RB-02"]


def test_use_search_routes_the_placeholder_through_a_better_searcher():
    idx = RunbookIndex.load()
    idx.use_search(lambda q, k: ["RB-13"][:k])
    assert [r.id for r in idx.search("anything", 3)] == ["RB-13"]
