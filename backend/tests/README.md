# tests/

Run: `pytest -q` (no Docker needed; uses fakeredis, a fake schema and the mock LLM).

| File | Covers |
|---|---|
| `conftest.py` | Demo schema, policy, graph runner fixture |
| `test_sql_validator.py` | Allow/deny, LIMIT, row filters, column permissions |
| `test_python_validator.py` | Imports, blocked calls, embedded SQL |
| `test_guardrails.py` | Input checks, PII, output scan |
| `test_redteam.py` | Prompt-injection and SQL-injection corpus (see `redteam/`) |
| `test_graph.py` | Full pipeline: SQL, Python, invalid, self-correction, cache, retry limit |
| `test_general_mode.py` | General mode: dialect parsing, statement policy, Python file-read rules, no-DB guarantee, cache per dialect |
| `test_api.py` | Auth, error envelope, rate limit, response shape (stubbed container) |
