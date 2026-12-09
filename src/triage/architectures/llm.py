"""Thin chat client: one call in, text and usage out. Injectable so tests need no network."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class ChatResult:
    text: str
    tokens_in: int
    tokens_out: int
    latency_ms: float
    model: str


class ChatClient(Protocol):
    model: str

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> ChatResult: ...


class OpenAIChat:
    """Chat completions with strict structured output. If the API rejects the JSON schema, falls
    back once to plain JSON mode; the caller validates the result with pydantic either way."""

    def __init__(self, model: str, client=None, temperature: float = 0.0, strict: bool = True):
        self.model = model
        self.temperature = temperature
        self.strict = strict
        self._client = client

    def _api(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI()
        return self._client

    def _format(self, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.strict:
            return {"type": "json_object"}
        return {
            "type": "json_schema",
            "json_schema": {"name": "triage_report", "strict": True, "schema": schema},
        }

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> ChatResult:
        started = time.perf_counter()
        try:
            resp = self._create(messages, schema)
        except Exception as exc:
            if (
                self.strict
                and type(exc).__name__ == "BadRequestError"
                and "schema" in str(exc).lower()
            ):
                self.strict = False  # remember: this endpoint rejects our schema
                resp = self._create(messages, schema)
            else:
                raise
        return ChatResult(
            text=resp.choices[0].message.content or "",
            tokens_in=resp.usage.prompt_tokens,
            tokens_out=resp.usage.completion_tokens,
            latency_ms=(time.perf_counter() - started) * 1000,
            model=self.model,
        )

    def _create(self, messages, schema):
        return self._api().chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            response_format=self._format(schema),
        )
