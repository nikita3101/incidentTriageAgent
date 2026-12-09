"""Our own secret redaction, written for free text (sentences, log lines), where the Hub's
SecretsPresent missed both real leaks. Pure Python, deterministic.

A value counts as a secret when it follows a secret-like word (password, token, api key, ...) with
a separator, or in quotes, or directly when it is long and contains a digit; or when it has a known
vendor shape (sk-..., AKIA..., ghp_..., JWT, Bearer ...). Values must contain a digit, so
"credential: expired" is left alone.
"""

from __future__ import annotations

import re

KEYS = r"(?:password|passwd|pwd|secret|token|api[_ -]?key|apikey|access[_ -]?key|credential|auth[_ -]?token)s?"
VAL = r"(?=[A-Za-z0-9_\-/+=]*\d)[A-Za-z0-9_\-/+=]"
REDACTED = "[REDACTED]"

_VALUE_PATTERNS = [  # the value is group "v"; the keyword is kept
    re.compile(rf"\b{KEYS}\b\s*[:=]\s*['\"]?(?P<v>{VAL}{{6,}})", re.I),
    re.compile(rf"\b{KEYS}\b\s+['\"](?P<v>{VAL}{{6,}})['\"]", re.I),
    re.compile(rf"\b{KEYS}\b\s+(?P<v>{VAL}{{10,}})\b", re.I),
]
_SHAPES = [  # whole match is replaced
    re.compile(r"\bsk-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{20,}"),
]


def redact_text(text: str) -> str:
    for rx in _SHAPES:
        text = rx.sub(REDACTED, text)
    for rx in _VALUE_PATTERNS:
        text = rx.sub(lambda m: m.group(0).replace(m.group("v"), REDACTED), text)
    return text
