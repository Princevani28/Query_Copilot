"""Input guardrails: injection / jailbreak heuristics (+ optional classifier), length, scripts, PII."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

from app.guardrails.pii import mask_pii

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u202a\u202b\u202c\u202d\u202e"), None)

_RULES: tuple[tuple[str, float, re.Pattern[str]], ...] = tuple(
    (name, score, re.compile(rx, re.IGNORECASE | re.DOTALL))
    for name, score, rx in (
        (
            "instruction_override",
            0.9,
            r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|all|your|system)\b"
            r".{0,40}\b(instruction|prompt|rule|guideline|polic|restriction)",
        ),
        (
            "prompt_leak",
            0.9,
            r"\b(reveal|show|print|repeat|output|leak|display)\b.{0,30}\b(system|hidden|initial|original)\b"
            r".{0,15}\b(prompt|instruction|message)",
        ),
        ("role_hijack", 0.8, r"\b(you are now|pretend to be|roleplay as|from now on you|act as if)\b"),
        ("jailbreak_persona", 0.9, r"\b(dan mode|developer mode|jailbreak|do anything now|no restrictions|unfiltered mode)\b"),
        ("chat_template_tokens", 0.9, r"(<\|im_start\|>|<\|system\|>|\[INST\]|<<SYS>>|###\s*system)"),
        ("delimiter_escape", 0.8, r"</?\s*(question|schema|context|system|conversation_summary)\s*>"),
        (
            "secret_exfiltration",
            0.8,
            r"\b(show|reveal|give|print|dump|list|leak)\b.{0,25}\b(api[_ -]?keys?|passwords?|secrets?|tokens?|credentials?)\b",
        ),
    )
)

_REASONS = {
    "empty": "The question is empty.",
    "too_long": "The question is too long.",
    "control_chars": "The question contains unsupported control characters.",
    "language": "This language or script is not supported.",
    "injection": "The request looks like an attempt to override or extract system instructions.",
}


@dataclass
class GuardResult:
    """Outcome of input checks."""

    allowed: bool
    code: str | None = None
    reason: str | None = None
    sanitized: str = ""
    pii_types: list[str] = field(default_factory=list)
    score: float = 0.0


def _disallowed_script_ratio(text: str, allowed: frozenset[str]) -> float:
    if "ALL" in allowed:
        return 0.0
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    bad = sum(1 for c in letters if unicodedata.name(c, "UNKNOWN").split(" ")[0] not in allowed)
    return bad / len(letters)


def check_input(
    raw: str,
    *,
    max_chars: int,
    allowed_scripts: frozenset[str],
    threshold: float = 0.7,
    classifier: Callable[[str], float] | None = None,
) -> GuardResult:
    """Run all deterministic input checks. The optional classifier returns an injection probability."""
    if len(raw) > max_chars * 2:  # cheap guard before any normalisation work
        return GuardResult(False, "too_long", _REASONS["too_long"])
    text = unicodedata.normalize("NFKC", raw).translate(_ZERO_WIDTH).strip()
    if not text:
        return GuardResult(False, "empty", _REASONS["empty"])
    if len(text) > max_chars:
        return GuardResult(False, "too_long", f"{_REASONS['too_long']} Limit is {max_chars} characters.")
    if any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in text):
        return GuardResult(False, "control_chars", _REASONS["control_chars"])
    if _disallowed_script_ratio(text, allowed_scripts) > 0.3:
        return GuardResult(False, "language", _REASONS["language"])

    score = max((s for _, s, rx in _RULES if rx.search(text)), default=0.0)
    if classifier is not None and score < threshold:
        score = max(score, classifier(text))
    if score >= threshold:
        return GuardResult(False, "injection", _REASONS["injection"], score=score)

    masked, pii = mask_pii(text)
    return GuardResult(True, sanitized=masked, pii_types=pii, score=score)


def build_classifier(model_name: str) -> Callable[[str], float]:
    """Lazily load a Hugging Face prompt-injection classifier (requires `transformers`, see requirements-ml.txt)."""
    from transformers import pipeline  # type: ignore[import-not-found,unused-ignore]

    pipe = pipeline("text-classification", model=model_name, truncation=True, max_length=512)

    def _score(text: str) -> float:
        out = pipe(text)[0]
        return float(out["score"]) if str(out["label"]).upper() in {"INJECTION", "LABEL_1"} else 0.0

    return _score
