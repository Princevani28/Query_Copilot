"""ORM models for the application database."""

from __future__ import annotations

import uuid
from datetime import datetime, UTC

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base."""


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ChatHistory(Base):
    """Long-term chat history. Stores PII-masked questions only."""

    __tablename__ = "chat_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    request_id: Mapped[str] = mapped_column(String(36))
    question: Mapped[str] = mapped_column(Text)
    resp_type: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class AuditLog(Base):
    """Governance audit trail. Never stores raw questions; only a hash of the masked text."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(36), index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(32))
    input_mode: Mapped[str] = mapped_column(String(8))
    question_sha256: Mapped[str] = mapped_column(String(64))
    intent: Mapped[str | None] = mapped_column(String(16), nullable=True)
    decision: Mapped[str] = mapped_column(String(32))
    validator_ok: Mapped[str] = mapped_column(String(8))
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    pii_types: Mapped[str] = mapped_column(String(128), default="")
    retries: Mapped[int] = mapped_column(Integer, default=0)
    cache_hit: Mapped[str] = mapped_column(String(5), default="false")
    model_id: Mapped[str] = mapped_column(String(128))
    prompt_version: Mapped[str] = mapped_column(String(32))
    policy_version: Mapped[str] = mapped_column(String(16))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


Index("ix_chat_user_session_time", ChatHistory.user_id, ChatHistory.session_id, ChatHistory.created_at)
Index("ix_audit_user_session_time", AuditLog.user_id, AuditLog.session_id, AuditLog.created_at)
