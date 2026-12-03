"""Audit trail: structured log line + Postgres row for every request. Raw questions are never stored."""

from __future__ import annotations

import hashlib
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import AuditLog

log = structlog.get_logger("audit")


class AuditService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def record(self, **f: Any) -> None:
        """Persist an audit entry. A failure to audit is logged loudly but does not break the user's request."""
        masked_q = f.pop("masked_question", "")
        row = AuditLog(
            request_id=f["request_id"],
            session_id=f.get("session_id"),
            user_id=f["user_id"],
            role=f["role"],
            input_mode=f["input_mode"],
            question_sha256=hashlib.sha256(masked_q.encode()).hexdigest(),
            intent=f.get("intent"),
            decision=f["decision"],
            validator_ok=str(f.get("validator_ok", "n/a")),
            blocked_reason=(f.get("blocked_reason") or None),
            pii_types=",".join(f.get("pii_types", [])),
            retries=f.get("retries", 0),
            cache_hit=str(bool(f.get("cache_hit"))).lower(),
            model_id=f["model_id"],
            prompt_version=f["prompt_version"],
            policy_version=f["policy_version"],
            latency_ms=f.get("latency_ms", 0),
        )
        log.info("audit", **{k: v for k, v in f.items() if k != "masked_question"})
        try:
            async with self.sessions() as s:
                s.add(row)
                await s.commit()
        except Exception as e:  # noqa: BLE001
            log.error("audit_persist_failed", error=type(e).__name__)
