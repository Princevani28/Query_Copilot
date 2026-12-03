"""Typed LangGraph state shared by the supervisor and all sub-agents."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

Intent = Literal["SQL", "PYTHON_CODE", "INVALID"]


class GraphState(TypedDict, total=False):
    # identity / request
    request_id: str
    user_id: str
    role: str
    session_id: str
    raw_input: str
    input_mode: Literal["text", "voice"]
    audio_path: str | None
    transcript: str | None
    text: str  # sanitised (PII-masked) question - the only text the LLM ever sees
    history_summary: str
    # request options
    query_mode: str  # 'general' (user-described schema, any dialect) | 'database' (connected DB + RBAC)
    dialect: str
    output_pref: str  # auto | sql | python
    schema_hint: str
    # guardrails
    guard_done: bool
    blocked_reason: str | None
    pii_types: list[str]
    # routing
    intent: str | None
    intent_confidence: float
    # schema
    schema_context: str | None
    schema_version: str | None
    schema_map: dict[str, list[str]]
    # cache / generation / validation
    cache_checked: bool
    cache_hit: bool
    generated_output: str | None
    previous_output: str | None
    feedback: list[str]
    validation_report: dict[str, Any] | None
    retry_count: int
    output_checked: bool
    # outcome
    errors: list[str]
    warnings: list[str]
    final_response: dict[str, Any] | None
    decision: str | None
    # supervisor control
    next: str
    steps: int
