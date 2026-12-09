"""Run one architecture over the golden set and print its scorecard.

    uv run python -m triage.harness.run --arch oracle --split dev
    uv run python -m triage.harness.run --arch constant --repeats 1
    uv run python -m triage.harness.run --arch B --split heldout --final   # checkpoint only

Held-out cases are scored only with --final, so iteration stays on the dev split.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ..config import SETTINGS
from ..golden.io import DEFAULT_DIR, load_cases, load_snapshot
from ..golden.models import GoldenCase
from ..world.models import IncidentSnapshot
from ..world.runbooks import RunbookIndex
from .fakes import ConstantArchitecture, OracleArchitecture, RandomArchitecture
from .runner import Architecture, run_architecture
from .scorecard import build_scorecard, render_markdown
from .scorers import score_run

Pairs = list[tuple[GoldenCase, IncidentSnapshot]]


def check_split_allowed(split: str, final: bool) -> None:
    if split != "dev" and not final:
        raise SystemExit(
            "Refusing to score held-out cases without --final. Iterate on dev; "
            "use --final only for a checkpoint you intend to report."
        )


def select(pairs: Pairs, split: str) -> Pairs:
    return [(c, s) for c, s in pairs if split == "all" or c.split == split]


def execute(
    arch: Architecture,
    pairs: Pairs,
    run_id: str,
    out_dir: Path,
    runbooks: RunbookIndex,
    repeats: int = 1,
    timeout_s: float | None = 120.0,
    split: str = "dev",
    final: bool = False,
    retrieval: str = "placeholder",
) -> dict:
    """Run, score and write the scorecard. Returns the scorecard dict."""
    results = run_architecture(arch, pairs, run_id, out_dir, runbooks, repeats, timeout_s)
    run_dir = Path(out_dir) / run_id
    by_id = {c.incident_id: (c, s) for c, s in pairs}
    scores = [score_run(*by_id[r.incident_id], runbooks, r, run_dir) for r in results]
    config = {
        "run_id": run_id,
        "arch": arch.name,
        "split": split,
        "repeats": repeats,
        "n_cases": len(pairs),
        "final": final,
        "uses_tools": arch.uses_tools,
        "timeout_s": timeout_s,
        "git_commit": _git_commit(),
        "retrieval": retrieval,
        "models": vars(SETTINGS.models),
        "created": datetime.now(UTC).isoformat(),
    }
    card = build_scorecard(
        scores, [c for c, _ in pairs], dict(Counter(r.status for r in results)), config
    )
    (run_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    (run_dir / "scorecard.json").write_text(
        json.dumps(card, indent=2, default=str), encoding="utf-8"
    )
    (run_dir / "scorecard.md").write_text(render_markdown(card), encoding="utf-8")
    return card


def _git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        return None


def install_hybrid_search(runbooks: RunbookIndex, rerank: bool):
    """Replace the token-overlap search with dense+BM25 (+rerank). Returns the retriever so
    architecture A uses the same one as the search_runbooks tool."""
    from ..retrieval.embedders import OpenAIEmbedder
    from ..retrieval.rerank import LLMReranker
    from ..retrieval.retriever import build_hybrid

    reranker = None
    if rerank:
        from openai import OpenAI

        reranker = LLMReranker(OpenAI(), SETTINGS.models.cheap)
    hy = build_hybrid(runbooks, "card", OpenAIEmbedder(SETTINGS.models.embed), reranker=reranker)
    runbooks.use_search(lambda q, k: [h.runbook_id for h in hy.retrieve(q, k)])
    return hy


def build_architecture(
    name: str, pairs: Pairs, runbooks: RunbookIndex, retriever=None
) -> Architecture:
    if name == "oracle":
        return OracleArchitecture({s.alert.alert_id: c for c, s in pairs}, runbooks)
    if name == "constant":
        return ConstantArchitecture()
    if name == "random":
        return RandomArchitecture()
    if name == "A":
        from ..architectures import RagArchitecture

        return RagArchitecture(runbooks, retriever=retriever)
    if name == "B":
        from ..architectures.b_react import ReactArchitecture

        return ReactArchitecture()
    if name == "C":
        from ..architectures.c_multi import MultiAgentArchitecture

        return MultiAgentArchitecture()
    raise SystemExit(f"unknown architecture '{name}'. Choose A, B, C, oracle, constant or random.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arch", required=True)
    ap.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--run-id")
    ap.add_argument("--golden-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out", type=Path, default=SETTINGS.runs_dir)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--final", action="store_true")
    ap.add_argument(
        "--guards",
        default="none",
        help="none|builtin|gai|builtin+gai (see architectures/guarded.py)",
    )
    ap.add_argument("--retrieval", choices=["placeholder", "hybrid", "hybrid-rerank"],
                    default="placeholder")  # fmt: skip
    args = ap.parse_args()
    check_split_allowed(args.split, args.final)

    runbooks = RunbookIndex.load()
    cases = load_cases(args.golden_dir)
    pairs = select([(c, load_snapshot(c, args.golden_dir)) for c in cases], args.split)
    retriever = None
    if args.retrieval != "placeholder":
        retriever = install_hybrid_search(runbooks, args.retrieval == "hybrid-rerank")
    arch = build_architecture(args.arch, pairs, runbooks, retriever)
    if args.guards != "none":
        from ..architectures.guarded import wrap_with_guards

        arch = wrap_with_guards(arch, args.guards)
    run_id = (
        args.run_id
        or f"{args.arch}{'' if args.guards == 'none' else '+' + args.guards}-{args.split}-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    )
    card = execute(
        arch,
        pairs,
        run_id,
        args.out,
        runbooks,
        args.repeats,
        args.timeout,
        args.split,
        args.final,
        args.retrieval,
    )
    print(render_markdown(card))
    print(f"written to {args.out / run_id}")


if __name__ == "__main__":
    main()
