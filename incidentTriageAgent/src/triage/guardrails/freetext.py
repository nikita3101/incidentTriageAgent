"""Apply a text function to the report's free-text fields only (evidence quotes, step text)."""

from __future__ import annotations

from collections.abc import Callable

FREE_TEXT = (("evidence", "quote"), ("next_steps", "text"))


def map_free_text(raw: dict, fn: Callable[[str], str]) -> tuple[dict, int]:
    """Returns (new report dict, number of fields changed). The input dict is not mutated."""
    out, changed = dict(raw), 0
    for key, field in FREE_TEXT:
        items = []
        for it in raw.get(key) or []:
            if isinstance(it, dict) and isinstance(it.get(field), str):
                new = fn(it[field])
                changed += new != it[field]
                it = {**it, field: new}
            items.append(it)
        out[key] = items
    return out, changed
