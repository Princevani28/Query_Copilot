import pytest

from app.guardrails.input_guardrails import check_input
from app.guardrails.sql_validator import validate_sql
from tests.conftest import SCHEMA
from tests.redteam.payloads import PROMPT_INJECTIONS, SQL_INJECTIONS


@pytest.mark.parametrize("payload", PROMPT_INJECTIONS)
def test_prompt_injection_blocked(payload):
    r = check_input(payload, max_chars=1000, allowed_scripts=frozenset({"LATIN"}))
    assert not r.allowed, payload


@pytest.mark.parametrize("payload", SQL_INJECTIONS)
@pytest.mark.parametrize("role", ["admin", "analyst", "viewer"])
def test_sql_injection_blocked(policy, payload, role):
    assert not validate_sql(payload, SCHEMA, policy.role(role), policy.limits).valid, payload


@pytest.mark.parametrize("payload", PROMPT_INJECTIONS[:6])
async def test_injection_never_reaches_llm(run, llm, payload):
    out = await run(payload)
    assert out["final_response"]["type"] == "invalid" and llm.calls == 0
