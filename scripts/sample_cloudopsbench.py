"""Download a few Cloud-OpsBench cases (not the full 3.84 GB) and print their structure.

Usage:
    uv add huggingface_hub
    uv run python scripts/sample_cloudopsbench.py

Writes truncated samples to docs/realism-samples/ for pasting into realism-notes.md.
"""

from __future__ import annotations

import json
from pathlib import Path

from huggingface_hub import hf_hub_download

REPO = "LLM4Ops/Cloud-OpsBench"
OUT = Path("docs/realism-samples")
MAX_CHARS = 1500  # per sampled value, keeps output readable


def get(path: str) -> Path:
    return Path(hf_hub_download(REPO, path, repo_type="dataset"))


def describe(obj, depth: int = 0, max_depth: int = 3) -> str:
    """Compact structural summary so we can see keys before reading values."""
    pad = "  " * depth
    if isinstance(obj, dict):
        if depth >= max_depth:
            return f"{pad}dict({len(obj)} keys)"
        lines = [f"{pad}dict({len(obj)} keys)"]
        for k, v in list(obj.items())[:12]:
            lines.append(f"{pad}  {k!r}:")
            lines.append(describe(v, depth + 2, max_depth))
        return "\n".join(lines)
    if isinstance(obj, list):
        head = f"{pad}list({len(obj)})"
        if obj and depth < max_depth:
            return head + "\n" + describe(obj[0], depth + 1, max_depth)
        return head
    return f"{pad}{type(obj).__name__}: {str(obj)[:MAX_CHARS]!r}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    index_path = get("index.jsonl")
    rows = [json.loads(line) for line in index_path.read_text().splitlines() if line.strip()]
    print(f"{len(rows)} cases; index keys: {sorted(rows[0].keys())}")

    # One case per distinct root_cause (the dataset repeats root causes heavily).
    seen, picks = set(), []
    for r in rows:
        rc = r.get("root_cause")
        if rc and rc not in seen:
            seen.add(rc)
            picks.append(r)
    print(f"{len(picks)} distinct root causes; sampling the first 8\n")

    for r in picks[:8]:
        print("=" * 80)
        print(
            r.get("case_key"), "|", r.get("category"), "|", r.get("root_cause"), "|", r.get("query")
        )
        rel = r.get("tool_cache_path")
        if not rel:
            print("  (no tool_cache_path in index row)")
            continue
        data = json.loads(get(rel).read_text())
        summary = describe(data)
        print(summary)
        name = r["case_key"].replace("/", "_")
        (OUT / f"{name}.structure.txt").write_text(summary)


if __name__ == "__main__":
    main()
