"""Runbook corpus loader plus a deliberately simple search.

`RunbookIndex.search` is a token-overlap placeholder so architecture A and the tools work in
Step 1. Step 5 replaces the internals with Qdrant (BM25 + dense, RRF) and a reranker; the
interface (query, top_k -> list[Runbook]) stays the same.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..schemas import CauseCategory

DEFAULT_DIR = Path(__file__).parent / "data" / "runbooks"
_STOP = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "has", "not", "all"}


@dataclass(frozen=True)
class Runbook:
    id: str
    title: str
    cause_category: CauseCategory  # eval-only metadata; never shown to agents
    body: str

    def snippet(self, n: int = 200) -> str:
        """First lines of the 'When to use' section, for search results."""
        match = re.search(r"## When to use\n(.+?)\n\n", self.body, re.S)
        text = (match.group(1) if match else self.body).strip().replace("\n", " ")
        return text[:n]


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 3 and t not in _STOP]


def parse_runbook(text: str) -> Runbook:
    parts = text.split("---\n", 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError("runbook must start with a --- frontmatter block")
    meta = {}
    for line in parts[1].strip().splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return Runbook(
        id=meta["id"],
        title=meta["title"],
        cause_category=CauseCategory(meta["cause"]),
        body=parts[2].strip(),
    )


class RunbookIndex:
    def __init__(self, runbooks: list[Runbook]):
        ids = [r.id for r in runbooks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate runbook ids")
        self._runbooks = sorted(runbooks, key=lambda r: r.id)
        self._searcher = None  # optional: (query, top_k) -> list[runbook id]; see use_search

    @classmethod
    def load(cls, directory: Path = DEFAULT_DIR) -> RunbookIndex:
        files = sorted(Path(directory).glob("*.md"))
        return cls([parse_runbook(f.read_text(encoding="utf-8")) for f in files])

    def all(self) -> list[Runbook]:
        return list(self._runbooks)

    def get(self, runbook_id: str) -> Runbook | None:
        return next((r for r in self._runbooks if r.id == runbook_id), None)

    def use_search(self, searcher) -> None:
        """Route `search` (and so the search_runbooks tool) through a better retriever."""
        self._searcher = searcher

    def search(self, query: str, top_k: int = 3) -> list[Runbook]:
        if self._searcher is not None:
            return [r for r in (self.get(i) for i in self._searcher(query, top_k)) if r]
        q = _tokens(query)
        scored = []
        for r in self._runbooks:
            title, body = _tokens(r.title), _tokens(r.body)
            score = sum(3 * title.count(t) + body.count(t) for t in q)
            if score > 0:
                scored.append((-score, r.id, r))
        scored.sort()
        return [r for _, _, r in scored[:top_k]]
