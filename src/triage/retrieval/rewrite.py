"""LLM query rewriting, kept separate so its cost and benefit can be measured on their own.

Two styles:
- symptoms: restate the alert and logs as a short plain-language symptom description
- hyde: write the "When to use / Symptoms" section of the runbook that would apply (HyDE)
The model sees exactly what the retriever sees (alert text and attached logs), never the label.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

DEFAULT_CACHE = Path("runs/cache/rewrites.json")

PROMPTS = {
    "symptoms": (
        "You help match monitoring alerts to troubleshooting runbooks. Given an alert and recent "
        "log lines from one service, write a short plain-language description of the observable "
        "symptoms: what is failing, the key error phrases kept verbatim, and which service or "
        "component they involve. Do not speculate beyond what the lines show. Leave out timestamps, "
        "ids and numbers that differ between incidents. Output 2 to 4 sentences, no preamble."
    ),
    "hyde": (
        "You help match monitoring alerts to troubleshooting runbooks. Given an alert and recent "
        "log lines from one service, write the 'When to use' sentence and the 'Symptoms' bullet "
        "list (2 to 4 bullets) of the internal runbook that would apply, in the style of a short "
        "runbook. Base it only on evidence in the lines. Output only those two sections."
    ),
}


class QueryRewriter:
    def __init__(self, model: str, style: str = "symptoms", cache_path: Path | None = DEFAULT_CACHE,
                 client=None):  # fmt: skip
        if style not in PROMPTS:
            raise ValueError(f"unknown rewrite style '{style}'; choose from {sorted(PROMPTS)}")
        self.model, self.style = model, style
        self.cache_path = Path(cache_path) if cache_path else None
        self._client = client
        self.tokens_in = self.tokens_out = self.api_calls = 0
        self._cache: dict[str, str] = {}
        if self.cache_path and self.cache_path.exists():
            self._cache = json.loads(self.cache_path.read_text(encoding="utf-8"))

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}\x00{self.style}\x00{text}".encode()).hexdigest()

    def _api(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI()
        return self._client

    def rewrite(self, query: str) -> str:
        key = self._key(query)
        if key not in self._cache:
            resp = self._api().chat.completions.create(
                model=self.model,
                temperature=0,
                max_tokens=250,
                messages=[
                    {"role": "system", "content": PROMPTS[self.style]},
                    {"role": "user", "content": query},
                ],
            )
            self.api_calls += 1
            self.tokens_in += resp.usage.prompt_tokens
            self.tokens_out += resp.usage.completion_tokens
            self._cache[key] = resp.choices[0].message.content.strip()
            if self.cache_path:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps(self._cache), encoding="utf-8")
        return self._cache[key]
