"""Composition root: builds and owns every long-lived resource."""

from __future__ import annotations

import asyncio
import contextlib
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

import structlog
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.agents.deps import AgentDeps
from app.agents.graph import build_graph
from app.config import Settings
from app.core.policy import Policy, load_policy
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.db.models import Base, User
from app.db.redis import make_redis
from app.db.session import make_app_engine, make_session_factory, make_target_engine
from app.guardrails.input_guardrails import build_classifier
from app.services.audit import AuditService
from app.services.cache import AnswerCache
from app.services.execution import ExecutionService
from app.services.llm import GuardedLLM, build_llm
from app.services.memory import HistoryService
from app.services.schema_service import SchemaService
from app.services.voice import Transcriber

log = structlog.get_logger()


@dataclass
class Container:
    settings: Settings
    policy: Policy
    app_engine: AsyncEngine
    target_engine: AsyncEngine
    schema: SchemaService
    execution: ExecutionService
    app_sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    limiter: RateLimiter
    history: HistoryService
    audit: AuditService
    llm: GuardedLLM
    graph: Any
    stack: AsyncExitStack
    tasks: list[asyncio.Task[None]] = field(default_factory=list)

    async def aclose(self) -> None:
        for t in self.tasks:
            t.cancel()
        await self.stack.aclose()
        await self.redis.aclose()
        await self.app_engine.dispose()
        await self.target_engine.dispose()


async def _init_db(engine: AsyncEngine, attempts: int = 10) -> None:
    for i in range(attempts):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                await conn.execute(text("ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS session_id VARCHAR(64)"))
                await conn.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_audit_user_session_time ON audit_log (user_id, session_id, created_at)")
                )
                await conn.execute(
                    text(
                        "UPDATE audit_log AS a SET session_id = h.session_id "
                        "FROM chat_history AS h WHERE a.request_id = h.request_id "
                        "AND a.user_id = h.user_id AND a.session_id IS NULL"
                    )
                )
            return
        except Exception as e:  # noqa: BLE001
            if i == attempts - 1:
                raise
            log.warning("db_not_ready", attempt=i + 1, error=type(e).__name__)
            await asyncio.sleep(2)


async def _seed_users(sessions: async_sessionmaker[AsyncSession], password: str) -> None:
    from sqlalchemy import select

    async with sessions() as s:
        if (await s.execute(select(User.id).limit(1))).first():
            return
        pw = hash_password(password)
        s.add_all([User(username=n, password_hash=pw, role=n) for n in ("admin", "analyst", "viewer")])
        await s.commit()
        log.warning("demo_users_seeded", users=["admin", "analyst", "viewer"])


async def _retention_loop(history: HistoryService, days: int) -> None:
    while True:
        try:
            n = await history.purge_older_than(days)
            log.info("retention_purge", rows=n)
        except Exception as e:  # noqa: BLE001
            log.error("retention_failed", error=type(e).__name__)
        await asyncio.sleep(6 * 3600)


async def build_container(s: Settings) -> Container:
    stack = AsyncExitStack()
    policy = load_policy(s.policy_path)
    app_engine, target_engine = make_app_engine(s), make_target_engine(s)
    sessions = make_session_factory(app_engine)
    redis = make_redis(s)
    await _init_db(app_engine)
    if s.seed_demo_users:
        await _seed_users(sessions, s.demo_user_password.get_secret_value())

    checkpointer: Any = None
    if s.checkpointer == "postgres":
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        checkpointer = await stack.enter_async_context(AsyncPostgresSaver.from_conn_string(s.checkpoint_dsn))
        await checkpointer.setup()
    else:
        from langgraph.checkpoint.memory import InMemorySaver

        checkpointer = InMemorySaver()

    llm = build_llm(s)
    if s.llm_provider == "mock":
        log.warning(
            "llm_mock_active",
            hint="Answers are placeholders. Set LLM_PROVIDER=groq|hf and a key. Check .env for duplicate LLM_PROVIDER lines.",
        )
    schema = SchemaService(target_engine, redis, s.schema_cache_ttl_s, s.dry_run_enabled)
    deps = AgentDeps(
        settings=s,
        policy=policy,
        schema=schema,
        cache=AnswerCache(redis, s.answer_cache_ttl_s),
        llm=llm,
        transcriber=Transcriber(s),
        injection_classifier=build_classifier(s.injection_classifier_model) if s.injection_classifier_enabled else None,
    )
    history = HistoryService(redis, sessions, s.history_window)
    audit = AuditService(sessions)
    execution = ExecutionService(s, policy, schema, target_engine, audit, llm.model_id)
    c = Container(
        settings=s,
        policy=policy,
        app_engine=app_engine,
        target_engine=target_engine,
        schema=schema,
        execution=execution,
        app_sessions=sessions,
        redis=redis,
        limiter=RateLimiter(redis),
        history=history,
        audit=audit,
        llm=llm,
        graph=build_graph(deps, checkpointer),
        stack=stack,
    )
    c.tasks.append(asyncio.create_task(_retention_loop(history, s.audit_retention_days)))
    return c


__all__ = ["Container", "build_container", "contextlib"]
