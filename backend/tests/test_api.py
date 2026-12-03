"""API-level tests with a stubbed container (no Postgres needed): auth, envelope, rate limit, response shape."""

from types import SimpleNamespace

import pytest
from fakeredis import FakeAsyncRedis
from fastapi.testclient import TestClient

from app.agents.deps import AgentDeps
from app.agents.graph import build_graph
from app.core.rate_limit import RateLimiter
from app.core.security import CurrentUser, create_token
from app.main import create_app
from app.services.cache import AnswerCache
from app.services.llm import CircuitBreaker, GuardedLLM
from tests.conftest import CountingLLM, FakeSchema


class _Hist:
    async def context(self, *a):
        return ""

    async def add_turn(self, *a):
        return None

    async def list(self, *a):
        return []

    async def list_sessions(self, *a):
        return [{"session_id": "s12345678", "title": "test", "turn_count": 1, "log_count": 1}]

    async def logs(self, *a):
        return [{"request_id": "r1", "decision": "rejected_input", "blocked_reason": "test"}]

    async def delete_session(self, *a):
        return 3


class _Audit:
    def __init__(self):
        self.rows = []

    async def record(self, **f):
        self.rows.append(f)


class _Execution:
    async def preview_sql(self, **fields):
        return {
            "valid": True,
            "executed": False,
            "preview": fields["code"],
            "errors": [],
            "warnings": [],
            "request_id": fields["request_id"],
        }

    async def run_python(self, **fields):
        return {
            "stdout": "42\n",
            "stderr": "",
            "error": None,
            "timed_out": False,
            "duration_ms": 10,
            "request_id": fields["request_id"],
        }


@pytest.fixture
def client(settings, policy):
    redis = FakeAsyncRedis(decode_responses=True)
    llm = GuardedLLM(CountingLLM(), 5, CircuitBreaker(5, 30))
    deps = AgentDeps(settings=settings, policy=policy, schema=FakeSchema(), cache=AnswerCache(redis, 60), llm=llm)
    c = SimpleNamespace(
        settings=settings,
        policy=policy,
        graph=build_graph(deps),
        history=_Hist(),
        audit=_Audit(),
        execution=_Execution(),
        limiter=RateLimiter(redis),
        llm=llm,
        redis=redis,
    )
    app = create_app()
    app.state.container = c
    tc = TestClient(app)
    tc.c = c  # type: ignore[attr-defined]
    return tc


def _auth(settings, role="analyst"):
    t = create_token(CurrentUser("u1", role, role), settings.jwt_secret.get_secret_value(), settings.jwt_algorithm, 5)
    return {"Authorization": f"Bearer {t}"}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_requires_auth_and_error_envelope(client):
    r = client.post("/api/v1/query/text", json={"question": "x"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated" and r.json()["error"]["request_id"]


def test_bad_token(client):
    r = client.post("/api/v1/query/text", json={"question": "x"}, headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_query_ok_and_audited(client, settings):
    r = client.post(
        "/api/v1/query/text",
        json={"question": "how many orders are there", "session_id": "s12345678"},
        headers=_auth(settings),
    )
    body = r.json()
    assert (
        r.status_code == 200
        and body["type"] == "sql"
        and set(body) >= {"type", "content", "explanation", "warnings", "request_id"}
    )
    assert client.c.audit.rows[-1]["decision"] == "allowed"
    assert client.c.audit.rows[-1]["session_id"] == "s12345678"
    assert "X-Request-ID" in r.headers


def test_invalid_question_shape(client, settings):
    body = client.post("/api/v1/query/text", json={"question": "tell me a joke"}, headers=_auth(settings)).json()
    assert body["type"] == "invalid" and body["content"].startswith("Invalid question")


def test_validation_error_envelope(client, settings):
    r = client.post("/api/v1/query/text", json={"question": ""}, headers=_auth(settings))
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_rate_limit(client, settings):
    settings.rate_limit_user_per_min = 2
    h = _auth(settings)
    codes = [client.post("/api/v1/query/text", json={"question": "count orders"}, headers=h).status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[-1] == 429


def test_history_sessions_and_session_logs(client, settings):
    headers = _auth(settings)
    sessions = client.get("/api/v1/history/sessions", headers=headers)
    logs = client.get("/api/v1/history/s12345678/logs", headers=headers)
    assert sessions.status_code == 200 and sessions.json()[0]["session_id"] == "s12345678"
    assert logs.status_code == 200 and logs.json()[0]["decision"] == "rejected_input"


def test_delete_session_transcript(client, settings):
    response = client.delete("/api/v1/history/s12345678", headers=_auth(settings))
    assert response.status_code == 200 and response.json() == {"deleted": 3}


def test_client_error_is_audited_for_session(client, settings):
    response = client.post(
        "/api/v1/history/client-error",
        json={"session_id": "s12345678", "input_mode": "voice", "status_code": 504},
        headers=_auth(settings),
    )
    assert response.status_code == 204
    log = client.c.audit.rows[-1]
    assert log["decision"] == "client_error"
    assert log["session_id"] == "s12345678"
    assert log["blocked_reason"] == "Browser request failed: HTTP 504."


def test_meta_public(client):
    r = client.get("/api/v1/meta")
    assert r.status_code == 200 and r.json()["mock_llm"] is True and len(r.json()["dialects"]) >= 8


def test_general_mode_request_fields(client, settings):
    body = {
        "question": "names of employees with salary above department average",
        "mode": "general",
        "dialect": "mysql",
        "output": "sql",
        "schema_hint": "employees(name, salary, dept_id)\ndepartment(dept_id, dept_average_salary)",
    }
    r = client.post("/api/v1/query/text", json=body, headers=_auth(settings))
    assert r.status_code == 200 and r.json()["type"] == "sql" and r.json()["dialect"] == "mysql"
    bad = client.post("/api/v1/query/text", json=dict(body, dialect="klingon"), headers=_auth(settings))
    assert bad.status_code == 422


def test_sql_preview_never_executes(client, settings):
    response = client.post(
        "/api/v1/execution/sql-preview",
        json={"code": "SELECT 1", "session_id": "s12345678"},
        headers=_auth(settings),
    )
    assert response.status_code == 200
    assert response.json()["valid"] and response.json()["executed"] is False


def test_python_execution_api_is_authenticated_and_returns_output(client, settings):
    response = client.post(
        "/api/v1/execution/python",
        json={"code": "print(42)", "session_id": "s12345678"},
        headers=_auth(settings),
    )
    assert response.status_code == 200 and response.json()["stdout"] == "42\n"
    unauthorized = client.post("/api/v1/execution/python", json={"code": "print(42)", "session_id": "s12345678"})
    assert unauthorized.status_code == 401
