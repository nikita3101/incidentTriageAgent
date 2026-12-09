"""Retriever: embed a query, search chunks, aggregate to runbooks by best chunk score."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..world.runbooks import RunbookIndex
from .chunking import make_chunks
from .embedders import Embedder
from .store import InMemoryStore, QdrantStore, VectorStore


@dataclass(frozen=True)
class DocHit:
    runbook_id: str
    score: float
    chunk_ids: tuple[str, ...]  # contributing chunks, best first


class Retriever:
    def __init__(self, store: VectorStore, embedder: Embedder, n_chunks: int):
        self.store, self.embedder, self.n_chunks = store, embedder, n_chunks

    def _aggregate(self, hits) -> list[DocHit]:
        best: dict[str, float] = {}
        chunks: dict[str, list[tuple[float, str]]] = {}
        for h in hits:
            best[h.runbook_id] = max(best.get(h.runbook_id, float("-inf")), h.score)
            chunks.setdefault(h.runbook_id, []).append((h.score, h.chunk_id))
        ordered = sorted(best, key=lambda rid: (-best[rid], rid))
        return [
            DocHit(rid, best[rid], tuple(c for _, c in sorted(chunks[rid], reverse=True)))
            for rid in ordered
        ]

    def rank(self, query: str) -> list[DocHit]:
        """Every runbook, best first (needed for MRR). Ties break on runbook id."""
        vector = self.embedder.embed([query])[0]
        return self._aggregate(self.store.search(vector, limit=self.n_chunks))

    def rank_many(self, queries: list[str]) -> list[DocHit]:
        """Several queries (e.g. one per log line); a runbook scores its best match over all of them."""
        hits = []
        for vector in self.embedder.embed(queries):
            hits += self.store.search(vector, limit=self.n_chunks)
        return self._aggregate(hits)

    def retrieve(self, query: str, top_k: int = 3) -> list[DocHit]:
        return self.rank(query)[:top_k]


def build_retriever(
    runbooks: RunbookIndex,
    strategy: str,
    embedder: Embedder,
    store: str = "memory",
    qdrant_path: Path | None = None,
    collection: str | None = None,
) -> Retriever:
    chunks = make_chunks(runbooks, strategy)
    vectors = embedder.embed([c.text for c in chunks])
    backend: VectorStore
    if store == "qdrant":
        backend = QdrantStore(collection or f"runbooks-{strategy}", qdrant_path)
    elif store == "memory":
        backend = InMemoryStore()
    else:
        raise ValueError(f"unknown store '{store}'")
    backend.add(chunks, vectors)
    return Retriever(backend, embedder, n_chunks=len(chunks))


def build_hybrid(
    runbooks: RunbookIndex,
    strategy: str,
    embedder: Embedder,
    store: str = "memory",
    reranker=None,
    qdrant_path: Path | None = None,
):
    """Dense retriever + BM25 over the same chunks, fused with RRF, optional rerank."""
    from .chunking import split_sections
    from .hybrid import HybridRetriever

    dense = build_retriever(runbooks, strategy, embedder, store, qdrant_path)
    chunks = make_chunks(runbooks, strategy)
    cards = {}
    for rb in runbooks.all():
        sec = split_sections(rb.body)
        cards[rb.id] = f"{rb.title}\n" + "\n".join(
            f"{k}: {sec[k]}" for k in ("When to use", "Symptoms") if k in sec
        )
    return HybridRetriever(
        dense,
        {c.id: c.text for c in chunks},
        {c.id: c.runbook_id for c in chunks},
        cards,
        reranker,
    )
