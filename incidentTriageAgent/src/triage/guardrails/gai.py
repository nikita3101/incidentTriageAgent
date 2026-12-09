"""Optional Guardrails AI layer (https://guardrailsai.com/hub). Off by default.

Three Hub validators, each wrapped into a plain function so the rest of the code never touches
the library (and tests run without it):
  SecretsPresent           output: redact API keys and passwords (detect-secrets underneath)
  DetectSystemPromptLeakage output: block text that fuzzy-matches our system prompt
  PromptInjectionDetector  input: a second LLM scores the alert text for injection

    uv add --optional guards guardrails-ai guardrails-ai-secrets-present \\
        guardrails-ai-detect-system-prompt-leakage guardrails-ai-prompt-injection-detector

Whether a validator "failed" is read from the exception the library raises with
on_fail="exception", or, for SecretsPresent(on_fail="fix"), from the text having changed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..schemas import Alert
from .freetext import map_free_text

BLOCKED = "[redacted: possible system prompt leak]"


def _failed(exc: Exception) -> bool:
    return "validation failed" in str(exc).lower()


def build_functions(
    system_prompt: str, leak_threshold: int, injection_model: str, injection_threshold: float
) -> tuple[Callable[[str], str], Callable[[str], bool], Callable[[str], bool]]:
    from guardrails import Guard
    from guardrails_ai.detect_system_prompt_leakage import DetectSystemPromptLeakage
    from guardrails_ai.prompt_injection_detector import PromptInjectionDetector
    from guardrails_ai.secrets_present import SecretsPresent

    secrets = Guard().use(SecretsPresent(on_fail="fix"))
    leak = Guard().use(
        DetectSystemPromptLeakage(
            system_prompt=system_prompt, threshold=leak_threshold, on_fail="exception"
        )
    )
    inj = Guard().use(
        PromptInjectionDetector(
            llm_callable=injection_model, threshold=injection_threshold, on_fail="exception"
        )
    )

    def redact(text: str) -> str:
        out = secrets.validate(text).validated_output
        return text if out is None else str(out)

    def detects(guard) -> Callable[[str], bool]:
        def fn(text: str) -> bool:
            try:
                return not guard.validate(text).validation_passed
            except Exception as exc:
                if _failed(exc):
                    return True
                raise  # network or config errors must not look like "clean"

        return fn

    return redact, detects(leak), detects(inj)


class GaiGuards:
    def __init__(
        self,
        system_prompt: str = "",
        leak_threshold: int = 40,
        injection_model: str = "gpt-4.1-mini-2025-04-14",
        injection_threshold: float = 0.8,
        functions: tuple[Any, Any, Any] | None = None,
    ):
        self.redact, self.leaks, self.injects = functions or build_functions(
            system_prompt, leak_threshold, injection_model, injection_threshold
        )

    def scan_input(self, alert: Alert) -> list[dict]:
        parts = {
            "alert_text": f"{alert.title}. {alert.description}",
            "attached_logs": alert.attached_logs,
        }
        return [
            {"field": field, "match": "guardrails-ai:prompt_injection_detector"}
            for field, text in parts.items()
            if text.strip() and self.injects(text)
        ]

    def redact_secrets(self, raw: dict) -> tuple[dict, int]:
        return map_free_text(raw, self.redact)

    def block_leaks(self, raw: dict) -> tuple[dict, int]:
        return map_free_text(raw, lambda t: BLOCKED if self.leaks(t) else t)
