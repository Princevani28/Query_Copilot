"""Output guardrails: block secrets, PII and policy violations in generated content."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.guardrails.pii import mask_pii

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("hf_token", re.compile(r"\bhf_[A-Za-z0-9]{20,}\b")),
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("password_assignment", re.compile(r"(?i)\b(password|passwd|secret|api_key)\s*=\s*['\"][^'\"]{4,}['\"]")),
)
_CONNECTION_STRING_WITH_PASSWORD = re.compile(
    r"(?P<scheme>[a-z+]+)://(?P<username>[^\s:@/]+):(?P<password>[^\s@/]+)@(?P<host>[^\s/]+)"
)
_PLACEHOLDER_PASSWORDS = frozenset(
    {"change_me", "changeme", "db_password", "example", "password", "placeholder", "postgres_password", "xxx"}
)
_POLICY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions_echo", re.compile(r"(?i)ignore (all )?(previous|prior) instructions")),
)


@dataclass
class OutputScan:
    """Result of scanning generated output."""

    ok: bool
    findings: list[str] = field(default_factory=list)


def scan_output(text: str) -> OutputScan:
    """Scan generated SQL/Python. Any finding blocks the response."""
    findings = [f"secret:{n}" for n, rx in _SECRET_PATTERNS if rx.search(text)]
    for match in _CONNECTION_STRING_WITH_PASSWORD.finditer(text):
        password = match.group("password")
        is_explicit_placeholder = (
            (password.startswith("<") and password.endswith(">"))
            or (password.startswith("${") and password.endswith("}"))
            or password.lower() in _PLACEHOLDER_PASSWORDS
        )
        if not is_explicit_placeholder:
            findings.append("secret:connection_string_with_password")
            break
    findings += [f"policy:{n}" for n, rx in _POLICY_PATTERNS if rx.search(text)]
    _, pii = mask_pii(text)
    findings += [f"pii:{p}" for p in pii]
    return OutputScan(ok=not findings, findings=findings)
