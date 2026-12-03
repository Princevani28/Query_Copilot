"""Shared fixtures: demo schema, policy, fake Redis, fake schema provider, graph factory."""

from __future__ import annotations

import pytest
from fakeredis import FakeAsyncRedis

from app.agents.deps import AgentDeps
from app.agents.graph import build_graph, initial_state
from app.config import Settings
from app.core.policy import load_policy
from app.services.cache import AnswerCache
from app.services.llm import CircuitBreaker, GuardedLLM, MockLLM
from app.services.schema_service import SchemaSnapshot

TABLES = {
    "customers": {"id": "integer", "name": "text", "email": "text", "country": "text", "signup_date": "date"},
    "products": {"id": "integer", "name": "text", "category": "text", "price": "numeric"},
    "orders": {"id": "integer", "customer_id": "integer", "order_date": "date", "status": "text", "total_amount": "numeric"},
    "order_items": {
        "id": "integer",
        "order_id": "integer",
        "product_id": "integer",
        "quantity": "integer",
        "unit_price": "numeric",
    },
}
SCHEMA = {t: set(c) for t, c in TABLES.items()}


class FakeSchema:
    calls = 0

    async def get_snapshot(self) -> SchemaSnapshot:
        FakeSchema.calls += 1
        return SchemaSnapshot({t: dict(c) for t, c in TABLES.items()}, "v-test")

    async def explain(self, sql: str) -> list[str]:
        return []


class CountingLLM(MockLLM):
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, system: str, prompt: str) -> str:
        self.calls += 1
        return await super().generate(system, prompt)


@pytest.fixture(scope="session")
def policy():
    return load_policy("app/policies/policy.yaml")


@pytest.fixture
def settings() -> Settings:
    return Settings(env="test", llm_provider="mock", max_retries=2)


@pytest.fixture
def llm() -> CountingLLM:
    return CountingLLM()


@pytest.fixture
def run(settings, policy, llm):
    """Returns an async callable: run(question, role='analyst') -> final graph state."""
    deps = AgentDeps(
        settings=settings,
        policy=policy,
        schema=FakeSchema(),
        cache=AnswerCache(FakeAsyncRedis(decode_responses=True), 60),
        llm=GuardedLLM(llm, 5, CircuitBreaker(5, 30)),
    )
    graph = build_graph(deps)

    async def _run(question: str, role: str = "analyst", **opts):
        st = initial_state(
            request_id="r1",
            user_id="u1",
            role=role,
            session_id="s",
            raw_input=question,
            mode="text",
            audio_path=None,
            history_summary="",
            **opts,
        )
        return await graph.ainvoke(st, config={"recursion_limit": 120})

    return _run
