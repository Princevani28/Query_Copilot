"""Deterministic PII detection and masking (regex + Luhn). Used before logging and before LLM calls."""

from __future__ import annotations

import re
from collections.abc import Callable

_Validator = Callable[[str], bool]


def _luhn(candidate: str) -> bool:
    digits = [int(c) for c in candidate if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_PATTERNS: list[tuple[str, re.Pattern[str], _Validator | None]] = [
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), None),
    ("CARD", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"), _luhn),
    ("SSN", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"), None),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4} \d{4} \d{4}(?!\d)"), None),
    ("PHONE", re.compile(r"(?<!\w)(?:\+\d{1,3}[ -]?)?\(?\d{3,5}\)?[ -]?\d{3}[ -]?\d{3,4}(?!\w)"), None),
    ("IPV4", re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"), None),
]


def mask_pii(text: str) -> tuple[str, list[str]]:
    """Return (masked_text, sorted list of PII types found).

    Known limitation: regex PII detection has false positives (long digit strings) and false
    negatives (names, addresses). Use a NER model (e.g. Presidio) for broader coverage.
    """
    found: set[str] = set()
    masked = text
    for label, pattern, validator in _PATTERNS:

        def _sub(match: re.Match[str], label: str = label, validator: _Validator | None = validator) -> str:
            if validator is not None and not validator(match.group(0)):
                return match.group(0)
            found.add(label)
            return f"[{label}]"

        masked = pattern.sub(_sub, masked)
    return masked, sorted(found)
