"""Hybrid retrieval: dense (Qdrant) + BM25 fused with RRF, then an optional rerank of the top N.

Same interface as `Retriever` (rank / retrieve), so architecture A and the `search_runbooks`
tool can use it unchanged. Results are runbook-level; payloads never carry the cause category.
"""

from __future__ import annotations

from .bm25 import BM25, rrf
from .reranker_types import RerankerLike
from .retriever import DocHit, Retriever


class HybridRetriever:
    def __init__(
        self,
        dense: Retriever,
        chunk_texts: dict[str, str],  # chunk_id -> text
        chunk_runbook: dict[str, str],  # chunk_id -> runbook_id
        runbook_cards: dict[str, str],  # runbook_id -> text shown to the reranker
        reranker: RerankerLike | None = None,
        rerank_top_n: int = 6,
        rrf_k: int = 60,
    ):
        self.dense, self.reranker = dense, reranker
        self.rerank_top_n, self.rrf_k = rerank_top_n, rrf_k
        self.cards = runbook_cards
        self._chunk_ids = sorted(chunk_texts)
        self._chunk_rb = [chunk_runbook[c] for c in self._chunk_ids]
        self._bm25 = BM25([chunk_texts[c] for c in self._chunk_ids])

    def bm25_rank(self, query: str) -> list[str]:
        best: dict[str, float] = {}
        for rid, s in zip(self._chunk_rb, self._bm25.scores(query), strict=True):
            best[rid] = max(best.get(rid, 0.0), s)
        return sorted(best, key=lambda r: (-best[r], r))

    def rank(self, query: str) -> list[DocHit]:
        dense = self.dense.rank(query)
        fused = rrf([[h.runbook_id for h in dense], self.bm25_rank(query)], self.rrf_k)
        order = [rid for rid, _ in fused]
        score = dict(fused)
        if self.reranker is not None and order:
            head = order[: self.rerank_top_n]
            new_head = self.reranker.rerank(query, [(r, self.cards[r]) for r in head])
            order = new_head + order[self.rerank_top_n :]
        return [DocHit(r, score[r], ()) for r in order]

    def retrieve(self, query: str, top_k: int = 3) -> list[DocHit]:
        return self.rank(query)[:top_k]
