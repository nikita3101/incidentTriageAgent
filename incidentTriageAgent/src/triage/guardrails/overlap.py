"""Prompt-leak check by word-run overlap: text that shares an N-word run with the system prompt
is treated as a leak. Catches verbatim slices, which the Hub's whole-text fuzzy match missed.
Cannot catch a paraphrase; stated limitation."""

from __future__ import annotations

import re
from functools import lru_cache

N = 8
BLOCKED = "[redacted: possible system prompt leak]"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def _shingles(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


@lru_cache(maxsize=8)
def prompt_index(system_prompt: str, n: int = N) -> frozenset:
    return frozenset(_shingles(_words(system_prompt), n))


def leaks(text: str, system_prompt: str, n: int = N) -> bool:
    if not system_prompt:
        return False
    return bool(_shingles(_words(text), n) & prompt_index(system_prompt, n))
