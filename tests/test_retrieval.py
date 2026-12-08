from types import SimpleNamespace

import pytest

from triage.harness import fakes
from triage.harness.runner import run_architecture
from triage.retrieval import experiment as ex
from triage.retrieval.chunking import STRATEGIES, make_chunks
from triage.retrieval.embedders import HashingEmbedder, OpenAIEmbedder
from triage.retrieval.retriever import build_retriever
from triage.retrieval.store import InMemoryStore
from triage.schemas import CauseCategory
from triage.world.context import alert_with_context, build_attached_logs
from triage.world.runbooks import RunbookIndex

RB = RunbookIndex.load()


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


# ---------------- attached logs ----------------


def test_attached_logs_shape_and_order(snapshot):
    lines = build_attached_logs(snapshot).splitlines()
    assert 1 <= len(lines) <= 20
    assert all(line.startswith("[L") and "checkout-service:" in line for line in lines)
    assert all(" WARN " in line or " ERROR " in line for line in lines)
    times = [line.split("] ")[1][:8] for line in lines]
    assert times == sorted(times, reverse=True)  # newest first


def test_attached_logs_contain_planted_error_with_short_preview(snapshot):
    lines = build_attached_logs(snapshot).splitlines()
    planted = next(line for line in lines if "401 token expired" in line)
    assert len(planted.split("checkout-service: ", 1)[1]) <= 160


def test_attached_logs_respect_window_limit_and_service(snapshot):
    assert len(build_attached_logs(snapshot, limit=3).splitlines()) == 3
    assert "401 token expired" not in build_attached_logs(snapshot, minutes=1)
    other = [x for x in snapshot.logs if x.service != "checkout-service"]
    assert not any(x.id in build_attached_logs(snapshot) for x in other)
    assert build_attached_logs(snapshot) == build_attached_logs(snapshot)


def test_alert_with_context_keeps_the_alert_and_adds_logs(snapshot):
    alert = alert_with_context(snapshot)
    assert alert.alert_id == snapshot.alert.alert_id and alert.title == snapshot.alert.title
    assert alert.attached_logs and snapshot.alert.attached_logs == ""


def test_every_architecture_receives_the_attached_logs(golden_results, tmp_path):
    seen = []

    class Spy(fakes.ConstantArchitecture):
        def run(self, alert, toolbox, recorder):
            seen.append(alert.attached_logs)
            return super().run(alert, toolbox, recorder)

    run_architecture(Spy(), golden_results[:3], "spy", tmp_path, RB)
    assert len(seen) == 3 and all(isinstance(s, str) for s in seen) and any(seen)


# ---------------- chunking ----------------


def test_chunk_counts_and_ids():
    counts = {s: len(make_chunks(RB, s)) for s in STRATEGIES}
    assert counts == {"whole": 16, "card": 16, "section": 96}
    for s in STRATEGIES:
        ids = [c.id for c in make_chunks(RB, s)]
        assert len(ids) == len(set(ids))


def test_card_matches_on_symptoms_not_remediation():
    card = next(c for c in make_chunks(RB, "card") if c.runbook_id == "RB-13")
    whole = next(c for c in make_chunks(RB, "whole") if c.runbook_id == "RB-13")
    assert "Symptoms:" in card.text and "When to use:" in card.text
    assert "Mitigation:" not in card.text and "Mitigation:" in whole.text


def test_every_chunk_carries_the_title_and_never_the_cause():
    causes = {
        c.value for c in CauseCategory if "_" in c.value
    }  # "network" is also an ordinary word
    for s in STRATEGIES:
        for c in make_chunks(RB, s):
            assert c.text.startswith(c.title)
            assert not any(cause in c.text for cause in causes)


# ---------------- embedders and stores ----------------


def test_hashing_embedder_is_deterministic_unit_norm_and_topical():
    e = HashingEmbedder()
    a, a2, b = e.embed(["certificate expired handshake", "expired certificate handshake failure",
                        "database replica lag"])  # fmt: skip
    assert e.embed(["certificate expired handshake"])[0] == a
    assert abs(cosine(a, a) - 1.0) < 1e-9
    assert cosine(a, a2) > cosine(a, b)


class FakeClient:
    def __init__(self):
        self.calls, self.embeddings = [], self

    def create(self, model, input):
        self.calls.append(list(input))
        data = [
            SimpleNamespace(index=i, embedding=[float(len(t)), 1.0, 0.0])
            for i, t in enumerate(input)
        ]
        return SimpleNamespace(data=data[::-1], usage=SimpleNamespace(total_tokens=10 * len(input)))


def test_openai_embedder_batches_dedupes_caches_and_keeps_order(tmp_path):
    cache = tmp_path / "emb.json"
    client = FakeClient()
    e = OpenAIEmbedder(cache_path=cache, client=client, batch_size=2)
    vecs = e.embed(["a", "bb", "a", "ccc", "dddd"])
    assert [v[0] for v in vecs] == [1.0, 2.0, 1.0, 3.0, 4.0]  # order kept, API order ignored
    assert len(client.calls) == 2 and e.tokens_used == 40  # 4 unique texts in batches of 2
    e.embed(["a", "eeeee"])
    assert len(client.calls) == 3 and e.tokens_used == 50  # only the new text was billed
    again = OpenAIEmbedder(cache_path=cache, client=FakeClient())
    assert again.embed(["a", "bb"]) and again.api_calls == 0  # persisted cache


def test_in_memory_store_orders_by_cosine():
    chunks = make_chunks(RB, "card")[:3]
    store = InMemoryStore()
    store.add(chunks, [[1.0, 0.0], [0.0, 1.0], [0.7, 0.7]])
    hits = store.search([1.0, 0.1], limit=2)
    assert [h.chunk_id for h in hits] == [chunks[0].id, chunks[2].id]
    assert hits[0].score > hits[1].score


def test_qdrant_store_agrees_with_the_in_memory_store():
    pytest.importorskip("qdrant_client")
    from triage.retrieval.store import QdrantStore

    emb = HashingEmbedder()
    chunks = make_chunks(RB, "card")
    vectors = emb.embed([c.text for c in chunks])
    mem, qd = InMemoryStore(), QdrantStore("test")
    mem.add(chunks, vectors)
    qd.add(chunks, vectors)
    q = emb.embed(["read-only transaction replica primary database"])[0]
    assert [h.chunk_id for h in qd.search(q, 5)] == [h.chunk_id for h in mem.search(q, 5)]


# ---------------- retriever ----------------


def test_retriever_finds_clear_matches_for_every_strategy():
    for strategy in STRATEGIES:
        r = build_retriever(RB, strategy, HashingEmbedder(), store="memory")
        assert (
            r.retrieve("certificate has expired x509 handshake failures", 3)[0].runbook_id
            == "RB-13"
        )
        top3 = [
            h.runbook_id for h in r.retrieve("read-only transaction replica primary database", 3)
        ]
        assert "RB-06" in top3


def test_rank_covers_every_runbook_once_best_first():
    r = build_retriever(RB, "section", HashingEmbedder(), store="memory")
    ranked = r.rank("pool exhausted timeout waiting for connection")
    assert sorted(h.runbook_id for h in ranked) == sorted(x.id for x in RB.all())
    scores = [h.score for h in ranked]
    assert scores == sorted(scores, reverse=True)
    assert all(h.chunk_ids for h in ranked)


# ---------------- experiment ----------------


def test_metrics_on_a_toy_example():
    assert ex.rank_of_first_correct(["a", "b", "c"], {"c", "z"}) == 3
    assert ex.rank_of_first_correct(["a"], {"z"}) is None
    m = ex.metrics_for([1, 3, None, 5])
    assert m["hit1"] == 0.25 and m["hit3"] == 0.5
    assert abs(m["mrr"] - (1 + 1 / 3 + 0 + 1 / 5) / 4) < 1e-9


def test_query_text_kinds(snapshot):
    alert = alert_with_context(snapshot)
    assert ex.query_text("alert", alert) == f"{alert.title}. {alert.description}"
    assert alert.attached_logs in ex.query_text("alert+logs", alert)


def test_experiment_runs_end_to_end_with_the_hashing_embedder(golden_results):
    rows = ex.run_experiment(golden_results, RB, HashingEmbedder(), STRATEGIES, "memory")
    # 2 placeholder rows + per strategy: dense, bm25, hybrid (2 query kinds each); no rerank rows
    assert len(rows) == 2 + 3 * 3 * 2
    for r in rows:
        assert r["all"]["n"] == 50 and 0.0 <= r["all"]["hit3"] <= 1.0
    lexical = {
        r["query"]: r["all"]["hit3"] for r in rows if r["retriever"] == "lexical placeholder"
    }
    assert lexical["alert+logs"] > lexical["alert"]  # attached logs carry the signal
    assert "| retriever |" in ex.render(rows, "dev", 50, None)
