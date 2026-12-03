"""Groq path end-to-end with a simulated Groq API (no network)."""

import httpx
import pytest
from fakeredis import FakeAsyncRedis

from app.agents.deps import AgentDeps
from app.agents.graph import build_graph, initial_state
from app.config import Settings
from app.services.cache import AnswerCache
from app.services.llm import CircuitBreaker, GroqClient, GuardedLLM, MockLLM, build_llm
from tests.conftest import FakeSchema

REPLY = "```sql\nSELECT e.name FROM employees e JOIN department d ON e.dept_id = d.dept_id WHERE e.salary > d.dept_average_salary\n```"


def _graph(handler, policy):
    s = Settings(env="test", llm_provider="groq", groq_api_key="gsk_test", max_retries=1)
    c = GroqClient(s)
    c._client = httpx.AsyncClient(
        base_url="http://x/v1", headers={"Authorization": "Bearer gsk_test"}, transport=httpx.MockTransport(handler)
    )
    deps = AgentDeps(
        settings=s,
        policy=policy,
        schema=FakeSchema(),
        cache=AnswerCache(FakeAsyncRedis(decode_responses=True), 60),
        llm=GuardedLLM(c, 5, CircuitBreaker(5, 30)),
    )
    return build_graph(deps)


def _state(q="names of employees paid above their department average salary"):
    return initial_state(
        request_id="r",
        user_id="u",
        role="analyst",
        session_id="s",
        raw_input=q,
        mode="text",
        audio_path=None,
        history_summary="",
        query_mode="general",
        dialect="postgresql",
        schema_hint="employees(emp_id, name, dept_id, salary)\ndepartment(dept_id, dept_average_salary)",
    )


async def test_groq_answer_flows_through_graph(policy):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"] = req.read().decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": REPLY}}]})

    out = await _graph(handler, policy).ainvoke(_state(), config={"recursion_limit": 100})
    fr = out["final_response"]
    assert fr["type"] == "sql" and fr["content"].startswith("SELECT e.name") and "```" not in fr["content"]
    assert "Mock model" not in " ".join(fr["warnings"])
    assert "employees(emp_id" in seen["body"] and "llama-3.3-70b-versatile" in seen["body"]


async def test_groq_bad_key_surfaces_cause(policy):
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Invalid API Key", "type": "invalid_request_error"}})

    out = await _graph(handler, policy).ainvoke(_state(), config={"recursion_limit": 100})
    assert out["decision"] == "error" and "401" in out["errors"][0] and "Invalid API Key" in out["errors"][0]


async def test_groq_invalid_sql_is_self_corrected(policy):
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        text = "DROP TABLE employees" if len(calls) == 1 else REPLY
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    out = await _graph(handler, policy).ainvoke(_state(), config={"recursion_limit": 100})
    assert out["final_response"]["type"] == "sql" and out["retry_count"] == 1 and len(calls) == 2


def test_missing_key_falls_back_to_mock_outside_prod():
    assert isinstance(build_llm(Settings(env="dev", llm_provider="groq")).inner, MockLLM)
    with pytest.raises(ValueError):
        build_llm(Settings(env="prod", llm_provider="groq", jwt_secret="x" * 40, seed_demo_users=False))
