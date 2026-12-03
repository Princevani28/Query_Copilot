"""Chat memory: Redis short-term window + PostgreSQL long-term history + deterministic summarisation."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, UTC
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import AuditLog, ChatHistory

_TABLE_RE = re.compile(r"\b(?:from|join)\s+([a-z_]\w*)", re.I)


def summarize_turns(turns: list[dict[str, Any]], keep_verbatim: int = 3, max_chars: int = 1200) -> str:
    """Token control without an LLM: last N turns verbatim (truncated), older ones compressed to table mentions."""
    if not turns:
        return ""
    older, recent = turns[:-keep_verbatim], turns[-keep_verbatim:]
    parts: list[str] = []
    if older:
        tables = sorted({m.lower() for t in older for m in _TABLE_RE.findall(t.get("content", ""))})
        parts.append(f"Earlier in this session ({len(older)} turns) the user worked with: {', '.join(tables) or 'n/a'}.")
    for t in recent:
        parts.append(f"User asked: {t['question'][:200]} -> you returned {t['type']}: {t['content'][:200]}")
    return "\n".join(parts)[:max_chars]


class HistoryService:
    """Redis list per (user, session) as a hot window; Postgres as the durable record."""

    def __init__(self, redis: Redis, sessions: async_sessionmaker[AsyncSession], window: int, ttl_s: int = 86400) -> None:
        self.redis, self.sessions, self.window, self.ttl_s = redis, sessions, window, ttl_s

    @staticmethod
    def _key(user_id: str, session_id: str) -> str:
        return f"hist:{user_id}:{session_id}"

    async def context(self, user_id: str, session_id: str) -> str:
        turns = await self._window(user_id, session_id)
        return summarize_turns(turns)

    async def _window(self, user_id: str, session_id: str) -> list[dict[str, Any]]:
        try:
            raw = await self.redis.lrange(self._key(user_id, session_id), -self.window, -1)
            if raw:
                return [json.loads(r) for r in raw]
        except Exception:  # noqa: BLE001
            pass
        async with self.sessions() as s:  # fallback: rebuild from Postgres
            rows = (
                (
                    await s.execute(
                        select(ChatHistory)
                        .where(ChatHistory.user_id == user_id, ChatHistory.session_id == session_id)
                        .order_by(ChatHistory.created_at.desc())
                        .limit(self.window)
                    )
                )
                .scalars()
                .all()
            )
        return [{"question": r.question, "type": r.resp_type, "content": r.content} for r in reversed(rows)]

    async def add_turn(self, user_id: str, session_id: str, request_id: str, question: str, resp_type: str, content: str) -> None:
        turn = {"question": question, "type": resp_type, "content": content}
        async with self.sessions() as s:
            s.add(
                ChatHistory(
                    user_id=user_id,
                    session_id=session_id,
                    request_id=request_id,
                    question=question,
                    resp_type=resp_type,
                    content=content,
                )
            )
            await s.commit()
        try:
            k = self._key(user_id, session_id)
            await self.redis.rpush(k, json.dumps(turn))
            await self.redis.ltrim(k, -self.window, -1)
            await self.redis.expire(k, self.ttl_s)
        except Exception:  # noqa: BLE001
            pass

    async def list(self, user_id: str, limit: int = 50, session_id: str | None = None) -> list[dict[str, Any]]:
        q = select(ChatHistory).where(ChatHistory.user_id == user_id)
        if session_id:
            q = q.where(ChatHistory.session_id == session_id)
        async with self.sessions() as s:
            rows = (await s.execute(q.order_by(ChatHistory.created_at.desc()).limit(limit))).scalars().all()
        return [
            {
                "id": r.id,
                "session_id": r.session_id,
                "request_id": r.request_id,
                "question": r.question,
                "type": r.resp_type,
                "content": r.content,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    async def list_sessions(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        async with self.sessions() as s:
            chat_rows = (
                await s.execute(
                    select(
                        ChatHistory.session_id,
                        func.min(ChatHistory.id).label("first_id"),
                        func.max(ChatHistory.created_at).label("updated_at"),
                        func.count(ChatHistory.id).label("turn_count"),
                    )
                    .where(ChatHistory.user_id == user_id)
                    .group_by(ChatHistory.session_id)
                )
            ).all()
            audit_rows = (
                await s.execute(
                    select(
                        AuditLog.session_id,
                        func.max(AuditLog.created_at).label("updated_at"),
                        func.count(AuditLog.id).label("log_count"),
                    )
                    .where(AuditLog.user_id == user_id, AuditLog.session_id.is_not(None))
                    .group_by(AuditLog.session_id)
                )
            ).all()

            sessions: dict[str, dict[str, Any]] = {}
            first_ids: list[int] = []
            for row in chat_rows:
                first_ids.append(row.first_id)
                sessions[row.session_id] = {
                    "session_id": row.session_id,
                    "title": "",
                    "updated_at": row.updated_at,
                    "turn_count": int(row.turn_count),
                    "log_count": 0,
                    "has_transcript": True,
                }
            for row in audit_rows:
                item = sessions.setdefault(
                    row.session_id,
                    {
                        "session_id": row.session_id,
                        "title": f"Deleted transcript · {row.session_id[-6:]}",
                        "updated_at": row.updated_at,
                        "turn_count": 0,
                        "log_count": 0,
                        "has_transcript": False,
                    },
                )
                item["updated_at"] = max(item["updated_at"], row.updated_at)
                item["log_count"] = int(row.log_count)

            if first_ids:
                titles = (
                    await s.execute(
                        select(ChatHistory.id, ChatHistory.question).where(
                            ChatHistory.user_id == user_id, ChatHistory.id.in_(first_ids)
                        )
                    )
                ).all()
                title_by_id = {row.id: row.question for row in titles}
                first_id_by_session = {row.session_id: row.first_id for row in chat_rows}
                for session_id, first_id in first_id_by_session.items():
                    sessions[session_id]["title"] = title_by_id.get(first_id, "Chat")

        ordered = sorted(sessions.values(), key=lambda item: item["updated_at"], reverse=True)[:limit]
        return [{**item, "updated_at": item["updated_at"].isoformat()} for item in ordered]

    async def logs(self, user_id: str, session_id: str, limit: int = 100) -> list[dict[str, Any]]:
        async with self.sessions() as s:
            rows = (
                (
                    await s.execute(
                        select(AuditLog)
                        .where(AuditLog.user_id == user_id, AuditLog.session_id == session_id)
                        .order_by(AuditLog.created_at.desc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
        return [
            {
                "request_id": row.request_id,
                "input_mode": row.input_mode,
                "decision": row.decision,
                "validator_ok": row.validator_ok,
                "blocked_reason": row.blocked_reason,
                "latency_ms": row.latency_ms,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]

    async def delete_session(self, user_id: str, session_id: str) -> int:
        """Delete a session's transcript and cache while retaining its diagnostic audit rows."""
        async with self.sessions() as s:
            res = await s.execute(delete(ChatHistory).where(ChatHistory.user_id == user_id, ChatHistory.session_id == session_id))
            await s.commit()
        await self.redis.delete(self._key(user_id, session_id))
        return int(getattr(res, "rowcount", 0) or 0)

    async def purge_older_than(self, days: int) -> int:
        """Retention job for history and audit rows."""
        cutoff = datetime.now(UTC) - timedelta(days=days)
        async with self.sessions() as s:
            a = await s.execute(delete(ChatHistory).where(ChatHistory.created_at < cutoff))
            b = await s.execute(delete(AuditLog).where(AuditLog.created_at < cutoff))
            await s.commit()
        return int(getattr(a, "rowcount", 0) or 0) + int(getattr(b, "rowcount", 0) or 0)
