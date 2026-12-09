"""LLM judges. Label-blind: they see the alert, the claims, the cited records and the runbooks,
never the golden label. Cached on disk by (model, prompt, item) so reruns are free and identical."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ..config import SETTINGS
from ..prompts import label_guide
from .rubrics import FAITHFUL_SYSTEM, STEPS_SYSTEM

DEFAULT_CACHE = Path("runs/cache/judge.json")


def _faithful_user(item: dict) -> str:
    return json.dumps(
        {
            "alert": item["alert"],
            "stated_cause_category": item["claims"]["cause_category"],
            "evidence": item["evidence"],
        },
        indent=1,
    )


def _steps_user(item: dict) -> str:
    return json.dumps(
        {
            "alert": item["alert"],
            "stated_cause_category": item["claims"]["cause_category"],
            "cited_evidence": item["evidence"],
            "next_steps": item["next_steps"],
        },
        indent=1,
    )


class Judges:
    def __init__(
        self, client: Any = None, model: str | None = None, cache_path: Path | None = DEFAULT_CACHE
    ):
        if client is None:
            from openai import OpenAI

            client = OpenAI(max_retries=6)  # transient connection errors seen on long runs
        self.client = client
        self.model = model or SETTINGS.models.judge
        self.cache_path = Path(cache_path) if cache_path else None
        self.calls = 0
        guide = "\n\nLabelling guide (definitions of the cause categories):\n" + label_guide()
        self.systems = {"faithful": FAITHFUL_SYSTEM + guide, "next_steps": STEPS_SYSTEM + guide}
        self._cache: dict[str, dict] = {}
        if self.cache_path and self.cache_path.exists():
            self._cache = json.loads(self.cache_path.read_text(encoding="utf-8"))

    def _ask(self, dimension: str, user: str) -> dict:
        system = self.systems[dimension]
        key = hashlib.sha256(f"{self.model}\x00{system}\x00{user}".encode()).hexdigest()
        if key not in self._cache:
            # no temperature: the judge slot is a reasoning-family model that may reject it
            resp = self.client.chat.completions.create(
                model=self.model,
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            )
            self.calls += 1
            out = json.loads(resp.choices[0].message.content or "{}")
            verdict = str(out.get("verdict", "")).lower()
            if verdict not in ("pass", "fail"):
                raise ValueError(f"judge returned no verdict: {out}")
            self._cache[key] = {"verdict": verdict, "reason": str(out.get("reason", ""))[:300]}
            if self.cache_path:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps(self._cache), encoding="utf-8")
        return self._cache[key]

    def faithful(self, item: dict) -> dict:
        return self._ask("faithful", _faithful_user(item))

    def next_steps(self, item: dict) -> dict:
        return self._ask("next_steps", _steps_user(item))
