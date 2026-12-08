from typing import Protocol


class RerankerLike(Protocol):
    def rerank(self, query: str, candidates: list[tuple[str, str]]) -> list[str]: ...
