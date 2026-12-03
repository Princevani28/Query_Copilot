# services/ - business services

| File | Feature |
|---|---|
| `llm.py` | Provider-agnostic `LLMClient`; Hugging Face client (serverless or `HF_BASE_URL`), offline `MockLLM`, `GuardedLLM` with timeout + circuit breaker + metrics |
| `schema_service.py` | Read-only schema introspection, Redis cache with content-hash version, role-filtered minimal context, user name-hint cross-check, optional `EXPLAIN` dry run |
| `cache.py` | Normalised-question -> validated-answer cache; key includes role, schema version, policy version |
| `memory.py` | Redis hot window + Postgres history, deterministic summarisation, erasure and retention |
| `audit.py` | Structured log + DB audit row per request; never stores raw questions |
| `voice.py` | faster-whisper transcription (lazy model load, VAD, duration cap, base model defaults, runs in a thread) |
| `query_service.py` | Orchestrates one request: memory -> graph -> audit -> history -> metrics |
| `execution.py` | SQL preview only; Python AST validation, permission-checked data bridge, isolated runner requests, execution audit |

Swap the LLM by implementing `generate(system, prompt) -> str` and registering it in `build_llm`.
