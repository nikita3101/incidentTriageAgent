"""Runbook chunking strategies.

The corpus is tiny (16 runbooks, ~135 words each, sections of 10-30 words), so the strategies differ
in *what text is embedded*, not in window size:

- whole:   one chunk per runbook (all sections)
- card:    title + "When to use" + "Symptoms" only; queries are symptoms, so match on symptoms
           and return the full runbook as context (small-to-big)
- section: one chunk per section, aggregated to the runbook by best score

Every chunk starts with the runbook title so a short section still carries its context.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..world.runbooks import Runbook, RunbookIndex

STRATEGIES = ("whole", "card", "section")


@dataclass(frozen=True)
class Chunk:
    id: str
    runbook_id: str
    title: str
    section: str  # "all", "card" or the section heading
    text: str  # the text that gets embedded


def split_sections(body: str) -> dict[str, str]:
    parts = re.split(r"\n## ", "\n" + body)
    out: dict[str, str] = {}
    for part in parts[1:]:
        heading, _, rest = part.partition("\n")
        out[heading.strip()] = rest.strip()
    return out


def chunks_for(rb: Runbook, strategy: str) -> list[Chunk]:
    sections = split_sections(rb.body)
    if strategy == "whole":
        text = rb.title + "\n" + "\n".join(f"{k}: {v}" for k, v in sections.items())
        return [Chunk(f"{rb.id}#all", rb.id, rb.title, "all", text)]
    if strategy == "card":
        keep = [f"{k}: {sections[k]}" for k in ("When to use", "Symptoms") if k in sections]
        return [Chunk(f"{rb.id}#card", rb.id, rb.title, "card", rb.title + "\n" + "\n".join(keep))]
    if strategy == "section":
        return [
            Chunk(f"{rb.id}#{k}", rb.id, rb.title, k, f"{rb.title}\n{k}: {v}")
            for k, v in sections.items()
        ]
    raise ValueError(f"unknown chunking strategy '{strategy}'; choose from {STRATEGIES}")


def make_chunks(runbooks: RunbookIndex, strategy: str) -> list[Chunk]:
    return [c for rb in runbooks.all() for c in chunks_for(rb, strategy)]
