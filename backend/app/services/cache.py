"""Normalised-question -> validated-output cache (keys include role, policy and schema versions)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from redis.asyncio import Redis


def normalize_question(q: str) -> str:
    """Lowercase, strip punctuation and collapse whitespace so trivial rephrasings share a cache entry."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s\[\]]", " ", q.lower())).strip()


class AnswerCache:
    """Only *validated* outputs are ever stored. TTL-bound; invalidated implicitly by schema/policy version change."""

    def __init__(self, redis: Redis, ttl_s: int) -> None:
        self.redis, self.ttl_s = redis, ttl_s

    @staticmethod
    def key(question: str, intent: str, role: str, schema_version: str, policy_version: str) -> str:
        h = hashlib.sha256(normalize_question(question).encode()).hexdigest()[:24]
        return f"qa:{schema_version}:{policy_version}:{role}:{intent}:{h}"

    async def get(self, key: str) -> dict[str, Any] | None:
        try:
            raw = await self.redis.get(key)
        except Exception:  # noqa: BLE001
            return None
        return json.loads(raw) if raw else None

    async def set(self, key: str, value: dict[str, Any]) -> None:
        try:
            await self.redis.set(key, json.dumps(value), ex=self.ttl_s)
        except Exception:  # noqa: BLE001
            pass
