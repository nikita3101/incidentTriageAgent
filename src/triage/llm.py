"""Thin OpenAI chat wrapper: one call, JSON out, every call traced with tokens, cost and latency."""

from __future__ import annotations

import json
from typing import Any

from .config import SETTINGS, cost_usd
from .schemas import EventType
from .tracing import TraceRecorder


def chat_json(
    client: Any, model: str, system: str, user: str, recorder: TraceRecorder, agent: str
) -> dict:
    """Raises on transport errors or non-JSON output; the harness records that as an 'error' run."""
    with recorder.timed() as t:
        resp = client.chat.completions.create(
            model=model,
            temperature=SETTINGS.temperature,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
    text = resp.choices[0].message.content or ""
    u = resp.usage
    recorder.emit(
        agent,
        EventType.LLM_CALL,
        model=model,
        tokens_in=u.prompt_tokens,
        tokens_out=u.completion_tokens,
        cost_usd=cost_usd(model, u.prompt_tokens, u.completion_tokens),
        latency_ms=t["ms"],
        result_preview=text,
    )
    return json.loads(text)
