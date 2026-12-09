"""Read and write the golden set on disk (cases.jsonl plus one gzipped snapshot per incident)."""

from __future__ import annotations

from pathlib import Path

from ..world.models import IncidentSnapshot
from .models import GoldenCase

DEFAULT_DIR = Path("evals/golden")


def load_cases(directory: Path = DEFAULT_DIR) -> list[GoldenCase]:
    path = Path(directory) / "cases.jsonl"
    return [GoldenCase.model_validate_json(x) for x in path.read_text().splitlines() if x.strip()]


def load_snapshot(case: GoldenCase, directory: Path = DEFAULT_DIR) -> IncidentSnapshot:
    return IncidentSnapshot.load(Path(directory) / case.snapshot_path)


def write_cases(cases: list[GoldenCase], directory: Path = DEFAULT_DIR) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    lines = [c.model_dump_json() for c in cases]
    (directory / "cases.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
