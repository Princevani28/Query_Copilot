import pytest

from app.core.errors import ApiError
from app.core.security import CurrentUser
from app.services.execution import ExecutionService, _python_database_queries
from tests.conftest import FakeSchema


def test_python_database_queries_extracts_literal_and_assigned_sql():
    source = """
from sqlalchemy import text
query = " SELECT id FROM customers "
first = pd.read_sql(text(query), engine)
second = pd.read_sql("SELECT name FROM customers", engine)
"""
    assert _python_database_queries(source) == ["SELECT id FROM customers", "SELECT name FROM customers"]


def test_python_database_queries_rejects_dynamic_query():
    source = "df = pd.read_sql(build_query(), engine)"
    with pytest.raises(ValueError, match="literal SQL"):
        _python_database_queries(source)


async def test_general_sql_preview_is_validated_but_never_executed(settings, policy):
    class Audit:
        rows = []

        async def record(self, **fields):
            self.rows.append(fields)

    audit = Audit()
    execution = ExecutionService(settings, policy, None, None, audit, "test-model")
    response = await execution.preview_sql(
        code="SELECT 1",
        query_mode="general",
        dialect="postgresql",
        session_id="s12345678",
        request_id="request-1",
        user=CurrentUser("user-1", "analyst", "analyst"),
    )
    assert response["valid"] is True
    assert response["executed"] is False
    assert response["preview"] == "SELECT 1"
    assert audit.rows[0]["decision"] == "sql_preview_valid"


async def test_python_database_bridge_enforces_role_permissions(settings, policy):
    class Audit:
        async def record(self, **fields):
            pass

    class NeverEngine:
        def connect(self):
            raise AssertionError("Denied SQL must not reach the database.")

    execution = ExecutionService(settings, policy, FakeSchema(), NeverEngine(), Audit(), "test-model")
    with pytest.raises(ApiError) as error:
        await execution.run_python(
            code=(
                "import pandas as pd\nfrom sqlalchemy import create_engine, text\n"
                "engine = create_engine(DATABASE_URL)\n"
                "df = pd.read_sql(text('SELECT email FROM customers'), engine)"
            ),
            query_mode="database",
            dialect="postgresql",
            session_id="s12345678",
            request_id="request-2",
            user=CurrentUser("user-1", "analyst", "analyst"),
        )
    assert error.value.code == "unsafe_python"


async def test_python_database_bridge_sends_only_permission_checked_rows(settings, policy, monkeypatch):
    class Audit:
        rows = []

        async def record(self, **fields):
            self.rows.append(fields)

    class Result:
        def mappings(self):
            return self

        def fetchmany(self, _count):
            return [{"id": 7, "name": "Ada"}]

        def keys(self):
            return ["id", "name"]

    class Connection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def execute(self, _query):
            return Result()

    class Engine:
        def connect(self):
            return Connection()

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "stdout": "1\n",
                "stderr": "",
                "error": None,
                "timed_out": False,
                "duration_ms": 20,
            }

    class HttpClient:
        posted = None

        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, _url, *, json, headers):
            self.posted = (json, headers)
            return Response()

    http = HttpClient()
    monkeypatch.setattr("app.services.execution.httpx.AsyncClient", lambda **kwargs: http)
    audit = Audit()
    execution = ExecutionService(settings, policy, FakeSchema(), Engine(), audit, "test-model")
    query = "SELECT id, name FROM customers"
    response = await execution.run_python(
        code=(
            "import pandas as pd\nfrom sqlalchemy import create_engine, text\n"
            "engine = create_engine(DATABASE_URL)\n"
            f"df = pd.read_sql(text({query!r}), engine)\nprint(df.shape[0])"
        ),
        query_mode="database",
        dialect="postgresql",
        session_id="s12345678",
        request_id="request-3",
        user=CurrentUser("user-1", "analyst", "analyst"),
    )
    posted, headers = http.posted
    assert response["stdout"] == "1\n"
    assert posted["datasets"][query]["rows"] == [{"id": 7, "name": "Ada"}]
    assert settings.target_database_url not in str(posted)
    assert headers["X-Runner-Key"] == settings.python_runner_api_key.get_secret_value()
    assert audit.rows[-1]["decision"] == "python_executed"
