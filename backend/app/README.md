# backend/app/

Application package. Dependency direction: `api -> services/agents -> guardrails/core/db`.

| File / folder | Feature |
|---|---|
| `main.py` | App factory, request-id/security-header/metrics middleware, lifespan |
| `container.py` | Composition root: engines, Redis, LLM, graph, checkpointer, retention task |
| `config.py` | Typed settings from env; refuses insecure prod config |
| `logging_conf.py` | structlog JSON logging with PII-masking processor |
| `observability.py` | Prometheus counters/histograms |
| `api/` | HTTP layer |
| `core/` | Auth, RBAC policy, rate limiting, error envelope |
| `db/` | Pooled async engines, ORM models, Redis client |
| `services/` | LLM, schema, cache, memory, audit, voice, request orchestration |
| `guardrails/` | Deterministic safety checks |
| `agents/` | LangGraph supervisor and sub-agents |
| `policies/` | Governance policy YAML |

Each subfolder has its own README.
