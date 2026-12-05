"""Embedders: OpenAI (cached on disk) for real runs, a hashing embedder for tests."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Protocol

DEFAULT_CACHE = Path("runs/cache/embeddings.json")  # under runs/, which is gitignored
_STOP = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "has", "not", "all"}


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Deterministic bag-of-words hashing vectors. Needs no network; for tests and plumbing checks.
    Its scores say nothing about real embedding quality."""

    def __init__(self, dim: int = 512):
        self.dim = dim
        self.name = f"hashing-{dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in re.findall(r"[a-z0-9]+", text.lower()):
                if len(tok) < 3 or tok in _STOP:
                    continue
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self.dim] += 1.0 if (h >> 20) & 1 else -1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


class OpenAIEmbedder:
    """OpenAI embeddings with a persistent cache keyed by (model, text): reruns cost nothing and
    results are identical. Tracks tokens used by real API calls (cache hits cost none)."""

    def __init__(
        self,
        model: str = "text-embedding-3-small",
        cache_path: Path | None = DEFAULT_CACHE,
        client=None,
        batch_size: int = 64,
    ):
        self.name = model
        self.model = model
        self.cache_path = Path(cache_path) if cache_path else None
        self._client = client
        self.batch_size = batch_size
        self.tokens_used = 0
        self.api_calls = 0
        self._cache: dict[str, list[float]] = {}
        if self.cache_path and self.cache_path.exists():
            self._cache = json.loads(self.cache_path.read_text(encoding="utf-8"))

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}\x00{text}".encode()).hexdigest()

    def _api(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI()
        return self._client

    def embed(self, texts: list[str]) -> list[list[float]]:
        missing = list(dict.fromkeys(t for t in texts if self._key(t) not in self._cache))
        for i in range(0, len(missing), self.batch_size):
            batch = missing[i : i + self.batch_size]
            resp = self._api().embeddings.create(model=self.model, input=batch)
            self.api_calls += 1
            self.tokens_used += resp.usage.total_tokens
            for text, item in zip(batch, sorted(resp.data, key=lambda d: d.index)):
                self._cache[self._key(text)] = [round(x, 7) for x in item.embedding]
        if missing and self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self._cache), encoding="utf-8")
        return [self._cache[self._key(t)] for t in texts]
