"""Builds the real architectures by name. B and C register here in later steps."""

from __future__ import annotations

from ..config import SETTINGS
from ..retrieval.embedders import OpenAIEmbedder
from ..retrieval.retriever import build_retriever
from ..world.runbooks import RunbookIndex
from .a_rag import RagArchitecture
from .llm import OpenAIChat


def build_real(name: str, runbooks: RunbookIndex):
    if name == "A":
        embedder = OpenAIEmbedder(SETTINGS.models.embed)  # embeddings are cached, so this is free
        retriever = build_retriever(runbooks, "card", embedder, store="qdrant")
        return RagArchitecture(retriever, runbooks, OpenAIChat(SETTINGS.models.cheap))
    raise SystemExit(
        f"architecture '{name}' is not built yet (available: oracle, constant, random, A)"
    )
