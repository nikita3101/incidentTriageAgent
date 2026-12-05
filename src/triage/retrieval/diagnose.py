"""Diagnose retrieval failures and test fixes: cleaned logs, per-line fusion, LLM query rewriting.

    uv run python -m triage.retrieval.diagnose --tier easy          # the cases that should be easy
    uv run python -m triage.retrieval.diagnose --no-llm             # skip the LLM rewrite variants

Every variant is run on all selected cases, not only the failures: a fix that rescues a failure but
breaks cases that currently pass is not a fix. Dev only unless --final.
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
from .embedders import HashingEmbedder, OpenAIEmbedder
from .experiment import metrics_for, rank_of_first_correct
from .queries import clean_query, fusion_queries, raw_query
from .retriever import Retriever, build_retriever
from .rewrite import QueryRewriter

LOCAL_VARIANTS = ["raw", "clean", "fusion"]


def diagnose(pairs, retriever: Retriever, rewriters: dict[str, QueryRewriter]) -> list[dict]:
    rows = []
    for case, snap in pairs:
        alert = alert_with_context(snap)
        correct = set(case.label.correct_runbook_ids)
        base = raw_query(alert)
        ranked = {
            "raw": retriever.rank(base),
            "clean": retriever.rank(clean_query(alert)),
            "fusion": retriever.rank_many(fusion_queries(alert)),
        }
        texts: dict[str, str] = {}
        for name, rewriter in rewriters.items():
            texts[name] = rewriter.rewrite(base)
            ranked[name] = retriever.rank(texts[name])
        ids = {v: [h.runbook_id for h in hits] for v, hits in ranked.items()}
        rows.append({
            "incident_id": case.incident_id,
            "tier": case.tier,
            "case": f"{case.label.cause_category.value}/{case.variant}",
            "correct": sorted(correct),
            "ranks": {v: rank_of_first_correct(i, correct) for v, i in ids.items()},
            "top3": {v: i[:3] for v, i in ids.items()},
            "texts": texts,
        })  # fmt: skip
    return rows


def _hit3(rank: int | None) -> bool:
    return rank is not None and rank <= 3


def summarize(rows: list[dict]) -> list[dict]:
    """Per variant: overall metrics plus failures fixed and passing cases broken versus 'raw'."""
    failing = {r["incident_id"] for r in rows if not _hit3(r["ranks"]["raw"])}
    out = []
    for v in rows[0]["ranks"]:
        m = metrics_for([r["ranks"][v] for r in rows])
        out.append({
            "variant": v,
            "hit1": m["hit1"], "hit3": m["hit3"], "mrr": m["mrr"],
            "fixed": sum(1 for r in rows if r["incident_id"] in failing and _hit3(r["ranks"][v])),
            "broken": sum(1 for r in rows if r["incident_id"] not in failing and not _hit3(r["ranks"][v])),
            "n_failing": len(failing), "n": len(rows),
        })  # fmt: skip
    return out


def render(rows: list[dict], runbooks: RunbookIndex, notes: list[str]) -> str:
    summ = summarize(rows)
    variants = list(rows[0]["ranks"])
    lines = [
        f"# Retrieval diagnosis ({len(rows)} cases, {summ[0]['n_failing']} fail hit@3 with the raw query)",
        "",
        "fixed = failing cases a variant rescues; broken = passing cases it breaks.",
        "",
        "| variant | hit@1 | hit@3 | MRR | fixed | broken |",
        "|---|---|---|---|---|---|",
    ]
    for s in summ:
        lines.append(f"| {s['variant']} | {s['hit1']:.0%} | {s['hit3']:.0%} | {s['mrr']:.2f} | "
                     f"{s['fixed']}/{s['n_failing']} | {s['broken']}/{s['n'] - s['n_failing']} |")  # fmt: skip
    lines += ["", "## Rank of the first correct runbook per case (1 is best)", "",
              "| case | tier | cause/variant | correct | " + " | ".join(variants) + " |",
              "|---|---|---|---|" + "---|" * len(variants)]  # fmt: skip
    for r in rows:
        lines.append(f"| {r['incident_id']} | {r['tier']} | {r['case']} | {','.join(r['correct'])} | "
                     + " | ".join(str(r['ranks'][v]) for v in variants) + " |")  # fmt: skip
    lines += ["", "## Failing cases in detail", ""]
    title = lambda rid: f"{rid} {runbooks.get(rid).title}"  # noqa: E731
    for r in rows:
        if _hit3(r["ranks"]["raw"]):
            continue
        lines.append(
            f"### {r['incident_id']} ({r['tier']}, {r['case']}); correct: {', '.join(r['correct'])}"
        )
        for v in variants:
            lines.append(
                f"- {v}: rank {r['ranks'][v]}; top 3: " + "; ".join(title(x) for x in r["top3"][v])
            )
        for name, text in r["texts"].items():
            lines.append(f"- {name} text: {text[:400]!r}")
        lines.append("")
    lines += notes
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", choices=["openai", "hashing"], default="openai")
    ap.add_argument("--model", default=SETTINGS.models.embed)
    ap.add_argument("--strategy", default="card")
    ap.add_argument("--store", choices=["memory", "qdrant"], default="qdrant")
    ap.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    ap.add_argument("--tier", choices=["all", "easy", "medium", "hard"], default="all")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--rewrite-model", default=SETTINGS.models.cheap)
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out", type=Path, default=SETTINGS.runs_dir / "retrieval")
    ap.add_argument("--final", action="store_true")
    args = ap.parse_args()
    check_split_allowed(args.split, args.final)

    runbooks = RunbookIndex.load()
    pairs = select(
        [(c, load_snapshot(c, args.golden_dir)) for c in load_cases(args.golden_dir)], args.split
    )
    if args.tier != "all":
        pairs = [(c, s) for c, s in pairs if c.tier == args.tier]
    embedder = HashingEmbedder() if args.embedder == "hashing" else OpenAIEmbedder(args.model)
    retriever = build_retriever(runbooks, args.strategy, embedder, store=args.store)
    rewriters = {} if args.no_llm else {
        f"rewrite_{style}": QueryRewriter(args.rewrite_model, style) for style in ("symptoms", "hyde")
    }  # fmt: skip
    rows = diagnose(pairs, retriever, rewriters)

    notes = []
    if rewriters:
        tin = sum(r.tokens_in for r in rewriters.values())
        tout = sum(r.tokens_out for r in rewriters.values())
        notes.append(f"Rewrite calls billed this run ({args.rewrite_model}): {tin} tokens in, {tout} out "
                     "(cached rewrites cost nothing).")  # fmt: skip
    text = render(rows, runbooks, notes)
    print(text)
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-diagnose-{args.strategy}-{args.split}-{args.tier}"
    (args.out / f"{stamp}.md").write_text(text, encoding="utf-8")
    (args.out / f"{stamp}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"written to {args.out / stamp}.md")


if __name__ == "__main__":
    main()
