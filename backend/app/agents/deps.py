"""Dependency bundle injected into every agent (keeps agents pure and easy to test)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.config import Settings
from app.core.policy import Policy
from app.services.cache import AnswerCache
from app.services.llm import GuardedLLM
from app.services.schema_service import SchemaSnapshot


class SchemaProvider(Protocol):
    async def get_snapshot(self) -> SchemaSnapshot: ...
    async def explain(self, sql: str) -> list[str]: ...


class AudioTranscriber(Protocol):
    async def transcribe(self, path: str) -> str: ...


@dataclass
class AgentDeps:
    settings: Settings
    policy: Policy
    schema: SchemaProvider
    cache: AnswerCache
    llm: GuardedLLM | Any
    transcriber: AudioTranscriber | None = None
    injection_classifier: Callable[[str], float] | None = None
    tools: dict[str, Any] = field(default_factory=dict)
