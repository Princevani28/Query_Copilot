"""Async SQLAlchemy engines with pooling and health checks (app DB read-write, target DB read-only)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings


def make_app_engine(s: Settings) -> AsyncEngine:
    """Engine for QueryCopilot's own tables (users, history, audit)."""
    return create_async_engine(
        s.app_database_url,
        pool_size=s.db_pool_size,
        max_overflow=s.db_max_overflow,
        pool_timeout=s.db_pool_timeout_s,
        pool_pre_ping=True,
        pool_recycle=1800,
    )


def make_target_engine(s: Settings) -> AsyncEngine:
    """Engine for the *queried* database. Use a read-only DB role; server-side read-only + timeout enforced too."""
    return create_async_engine(
        s.target_database_url,
        pool_size=max(2, s.db_pool_size // 2),
        max_overflow=s.db_max_overflow,
        pool_timeout=s.db_pool_timeout_s,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={
            "server_settings": {
                "default_transaction_read_only": "on",
                "statement_timeout": str(s.db_statement_timeout_ms),
                "application_name": "querycopilot-introspection",
            }
        },
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory (expire_on_commit disabled for async use)."""
    return async_sessionmaker(engine, expire_on_commit=False)
