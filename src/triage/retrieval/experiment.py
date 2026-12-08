"""Retrieval-only experiment: which chunking and query give the right runbook in the top 3?

    uv run python -m triage.retrieval.experiment --embedder openai
    uv run python -m triage.retrieval.experiment --embedder hashing   # plumbing check, no API key

Select on dev only. Held-out needs --final and is for the single number you report at the end.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from ..config import SETTINGS
from ..golden.io import DEFAULT_DIR, load_cases, load_snapshot
from ..harness.run import check_split_allowed, select
from ..world.context import alert_with_context
from ..world.runbooks import RunbookIndex
from .chunking import STRATEGIES
from .embedders import Embedder, HashingEmbedder, OpenAIEmbedder
from .retriever import build_hybrid, build_retriever

QUERY_KINDS = ("alert", "alert+logs")


def query_text(kind: str, alert) -> str:
    base = f"{alert.title}. {alert.description}"
    if kind == "alert":
        return base
    if kind == "alert+logs":
        return base + ("\n" + alert.attached_logs if alert.attached_logs else "")
    raise ValueError(f"unknown query kind '{kind}'")


def rank_of_first_correct(ranked_ids: list[str], correct: set[str]) -> int | None:
    for i, rid in enumerate(ranked_ids, 1):
        if rid in correct:
            return i
    return None


def metrics_for(ranks: list[int | None]) -> dict[str, float]:
    n = len(ranks)
    return {
        "n": n,
        "hit1": sum(r == 1 for r in ranks) / n,
        "hit3": sum(r is not None and r <= 3 for r in ranks) / n,
        "mrr": sum(1 / r for r in ranks if r) / n,
    }


def evaluate(rank_fn, pairs, kind: str) -> dict[str, dict[str, float]]:
    """rank_fn(query) -> ranked runbook ids. Returns metrics overall and per tier."""
    by_tier: dict[str, list[int | None]] = {"easy": [], "medium": [], "hard": []}
    for case, snap in pairs:
        ranked = rank_fn(query_text(kind, alert_with_context(snap)))
        by_tier[case.tier].append(
            rank_of_first_correct(ranked, set(case.label.correct_runbook_ids))
        )
    everything = [r for ranks in by_tier.values() for r in ranks]
    return {"all": metrics_for(everything), **{t: metrics_for(r) for t, r in by_tier.items() if r}}


def run_experiment(
    pairs, runbooks: RunbookIndex, embedder: Embedder, strategies, store: str, reranker=None
) -> list[dict]:
    rows = []
    # reference: the Step 1 token-overlap placeholder, for context only
    for kind in QUERY_KINDS:
        res = evaluate(lambda q: [r.id for r in runbooks.search(q, 16)], pairs, kind)
        rows.append({"retriever": "lexical placeholder", "chunking": "-", "query": kind, **res})
    for strategy in strategies:
        retriever = build_retriever(runbooks, strategy, embedder, store=store)
        for kind in QUERY_KINDS:
            res = evaluate(lambda q: [h.runbook_id for h in retriever.rank(q)], pairs, kind)
            rows.append({"retriever": embedder.name, "chunking": strategy, "query": kind, **res})
        # Step 5: BM25 alone, then dense + BM25 (RRF), then + LLM rerank of the fused top 6
        variants = [("bm25", None, True), ("hybrid", None, False)]
        if reranker is not None:
            variants.append(("hybrid+rerank", reranker, False))
        for label, rr, bm25_only in variants:
            hy = build_hybrid(runbooks, strategy, embedder, store=store, reranker=rr)
            for kind in QUERY_KINDS:
                fn = hy.bm25_rank if bm25_only else (lambda q: [h.runbook_id for h in hy.rank(q)])
                rows.append(
                    {"retriever": label, "chunking": strategy, "query": kind,
                     **evaluate(fn, pairs, kind)}
                )  # fmt: skip
    return rows


def render(rows: list[dict], split: str, n_cases: int, tokens: int | None) -> str:
    lines = [
        f"# Retrieval experiment ({split}, {n_cases} cases)",
        "",
        "hit@3 = a correct runbook is among the top 3 distinct runbooks; MRR over all 16.",
        "",
        "| retriever | chunking | query | hit@1 | hit@3 | MRR | hit@3 easy | medium | hard |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        tiers = " | ".join(
            f"{r[t]['hit3']:.0%}" if t in r else "-" for t in ("easy", "medium", "hard")
        )
        a = r["all"]
        lines.append(
            f"| {r['retriever']} | {r['chunking']} | {r['query']} | {a['hit1']:.0%} | "
            f"{a['hit3']:.0%} | {a['mrr']:.2f} | {tiers} |"
        )
    if tokens is not None:
        lines += ["", f"Embedding tokens billed in this run: {tokens} (cached texts cost nothing)."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", choices=["openai", "hashing"], default="openai")
    ap.add_argument("--model", default=SETTINGS.models.embed)
    ap.add_argument("--strategies", default=",".join(STRATEGIES))
    ap.add_argument("--store", choices=["memory", "qdrant"], default="qdrant")
    ap.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out", type=Path, default=SETTINGS.runs_dir / "retrieval")
    ap.add_argument("--rerank", action="store_true", help="add LLM-rerank rows (uses gpt-4.1-mini)")
    ap.add_argument("--final", action="store_true")
    args = ap.parse_args()
    check_split_allowed(args.split, args.final)

    runbooks = RunbookIndex.load()
    pairs = select(
        [(c, load_snapshot(c, args.golden_dir)) for c in load_cases(args.golden_dir)], args.split
    )
    embedder = HashingEmbedder() if args.embedder == "hashing" else OpenAIEmbedder(args.model)
    reranker = None
    if args.rerank:
        from openai import OpenAI

        from .rerank import LLMReranker

        reranker = LLMReranker(OpenAI(), SETTINGS.models.cheap)
    rows = run_experiment(
        pairs, runbooks, embedder, args.strategies.split(","), args.store, reranker
    )
    tokens = getattr(embedder, "tokens_used", None)
    text = render(rows, args.split, len(pairs), tokens)
    print(text)
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{embedder.name}-{args.split}"
    (args.out / f"{stamp}.md").write_text(text, encoding="utf-8")
    (args.out / f"{stamp}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"written to {args.out / stamp}.md")


if __name__ == "__main__":
    main()
