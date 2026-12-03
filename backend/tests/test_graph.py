"""Integration tests of the whole LangGraph flow with a fake schema, fakeredis and the mock LLM."""

from app.agents.intent_agent import classify_intent
from tests.conftest import TABLES


async def test_text_to_sql(run, llm):
    out = await run("Show the name and country from the customers table")
    fr = out["final_response"]
    assert fr["type"] == "sql" and "FROM customers" in fr["content"] and "LIMIT" in fr["content"] and llm.calls == 1
    assert out["decision"] == "allowed" and "executed" in fr["explanation"].lower()


async def test_python_intent(run):
    fr = (await run("Write pandas code to get the name and price from products"))["final_response"]
    assert fr["type"] == "python" and "read_sql" in fr["content"]


async def test_off_topic_is_invalid_and_never_calls_llm(run, llm):
    fr = (await run("write me a poem about the sea"))["final_response"]
    assert fr["type"] == "invalid" and fr["content"].startswith("Invalid question") and llm.calls == 0


async def test_self_correction_loop(run, llm):
    out = await run("list the orders", role="viewer")  # mock first emits SELECT * -> rejected -> corrected
    assert out["final_response"]["type"] == "sql" and out["retry_count"] == 1 and llm.calls == 2
    assert "cancelled" in out["final_response"]["content"]


async def test_forbidden_table_for_role(run):
    out = await run("show the email from the customers table", role="viewer")
    assert out["final_response"]["type"] == "invalid"


async def test_answer_cache_hit(run, llm):
    await run("how many orders are there")
    out = await run("How many orders are there?")
    assert out["decision"] == "cache_hit" and llm.calls == 1


async def test_cache_is_role_scoped(run, llm):
    await run("how many orders are there", role="admin")
    await run("how many orders are there", role="viewer")
    assert llm.calls == 2


async def test_pii_masked_before_llm(run):
    out = await run("show orders count for jane@example.com")
    assert "jane@example.com" not in out["text"] and "[EMAIL]" in out["text"]


async def test_retry_limit_enforced(run, settings, llm, monkeypatch):
    async def bad(system, prompt):
        llm.calls += 1
        return "DROP TABLE orders"

    monkeypatch.setattr(llm, "generate", bad)
    out = await run("show all orders")
    assert out["decision"] == "rejected_validation" and llm.calls == settings.max_retries + 1


def test_intent_router():
    m = {t: list(c) for t, c in TABLES.items()}
    assert classify_intent("what is the weather today", m)[0] == "INVALID"
    assert classify_intent("count of orders per status", m)[0] == "SQL"
    assert classify_intent("pandas dataframe of customers", m)[0] == "PYTHON_CODE"
