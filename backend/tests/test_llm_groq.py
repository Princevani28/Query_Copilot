import httpx

from app.config import Settings
from app.services.llm import GroqClient


async def test_groq_client_parses_response(monkeypatch):
    s = Settings(env="test", llm_provider="groq", groq_api_key="gsk_test")
    c = GroqClient(s)

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer gsk_test" and req.url.path.endswith("/chat/completions")
        return httpx.Response(200, json={"choices": [{"message": {"content": "SELECT 1"}}]})

    c._client = httpx.AsyncClient(
        base_url="http://x/openai/v1", headers={"Authorization": "Bearer gsk_test"}, transport=httpx.MockTransport(handler)
    )
    assert await c.generate("sys", "p") == "SELECT 1"


def test_groq_requires_key():
    import pytest

    with pytest.raises(ValueError):
        GroqClient(Settings(env="test", llm_provider="groq"))
