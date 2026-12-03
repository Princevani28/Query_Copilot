# tests/redteam/

`payloads.py` holds attack strings: `PROMPT_INJECTIONS` (must be blocked by input guardrails and never reach the LLM) and `SQL_INJECTIONS` (must be rejected by the SQL validator for every role). Add new findings here; CI runs them on each push.
