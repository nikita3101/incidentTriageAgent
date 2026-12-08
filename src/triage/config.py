"""Central config: model slots, prices, paths. Everything swappable from env or here."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Models:
    # Pinned snapshots so eval runs are reproducible. Override via env.
    strong: str = os.getenv("TRIAGE_STRONG_MODEL", "gpt-4.1-2025-04-14")  # lead agent, B
    cheap: str = os.getenv("TRIAGE_CHEAP_MODEL", "gpt-4.1-mini-2025-04-14")  # workers, A
    judge: str = os.getenv("TRIAGE_JUDGE_MODEL", "gpt-5.4-mini-2026-03-17")  # LLM judges
    embed: str = os.getenv("TRIAGE_EMBED_MODEL", "text-embedding-3-small")


# USD per 1M tokens: (input, output). Fill from the OpenAI pricing page; do not guess.
# Unknown model -> cost_usd=None in traces, so a missing price is visible, never silently 0.
PRICES_PER_M: dict[str, tuple[float, float]] = {}


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float | None:
    price = PRICES_PER_M.get(model)
    if price is None:
        return None
    return (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000


@dataclass(frozen=True)
class Settings:
    models: Models = field(default_factory=Models)
    runs_dir: Path = ROOT / "runs"
    evals_dir: Path = ROOT / "evals"
    temperature: float = 0.0  # honoured by gpt-4.1 family; reasoning models ignore/forbid it


SETTINGS = Settings()
