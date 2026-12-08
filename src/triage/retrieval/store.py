"""Vector stores. Qdrant (embedded local mode) for real runs, a pure-Python store for tests.

Payloads hold the runbook id, title and section only. They never carry the cause category, so
nothing an agent can read reveals the label.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .chunking import Chunk


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    runbook_id: str
    score: float  # cosine similarity, higher is closer


class VectorStore(Protocol):
    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...
    def search(self, vector: list[float], limit: int) -> list[Hit]: ...


def _unit(v: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


class InMemoryStore:
    def __init__(self) -> None:
        self._items: list[tuple[Chunk, list[float]]] = []

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        self._items += [(c, _unit(v)) for c, v in zip(chunks, vectors, strict=True)]

    def search(self, vector: list[float], limit: int) -> list[Hit]:
        q = _unit(vector)
        scored = [
            Hit(c.id, c.runbook_id, sum(a * b for a, b in zip(q, v, strict=True)))
            for c, v in self._items
        ]
        scored.sort(key=lambda h: (-h.score, h.chunk_id))
        return scored[:limit]


class QdrantStore:
    """Qdrant in embedded local mode: no server, no Docker. path=None keeps everything in memory;
    a path persists the collection on disk (use a folder under runs/, which is gitignored)."""

    def __init__(self, collection: str = "runbooks", path: Path | None = None) -> None:
        from qdrant_client import QdrantClient

        self.collection = collection
        self.client = QdrantClient(path=str(path)) if path else QdrantClient(location=":memory:")

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        from qdrant_client.models import Distance, PointStruct, VectorParams

        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE),
        )
        points = [
            PointStruct(
                id=i,
                vector=v,
                payload={"chunk_id": c.id, "runbook_id": c.runbook_id, "title": c.title,
                         "section": c.section},
            )
            for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
        ]  # fmt: skip
        self.client.upsert(self.collection, points=points)

    def search(self, vector: list[float], limit: int) -> list[Hit]:
        res = self.client.query_points(self.collection, query=vector, limit=limit)
        return [
            Hit(p.payload["chunk_id"], p.payload["runbook_id"], float(p.score)) for p in res.points
        ]
