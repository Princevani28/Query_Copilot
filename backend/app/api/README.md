# api/ - HTTP layer

**Feature:** versioned REST endpoints with Pydantic models and a consistent error format.

- `routes.py` - auth/query routes, SQL preview and isolated Python execution, session-grouped history (`GET /history/sessions`, `GET /history?session_id=...`), per-session diagnostics and transcript deletion, plus `/health`, `/ready`, `/metrics`.
- `schemas.py` - request/response models. `TextQueryRequest` accepts `mode` (general|database), `dialect`, `output` (auto|sql|python) and `schema_hint`. `GET /api/v1/meta` is public and reports the active LLM. `QueryResponse = {type: sql|python|invalid, content, explanation, warnings, request_id}` (+ optional `transcript` for voice).

Notes: query/history routes depend on `enforce_rate_limit` (which also authenticates). Voice uploads are size-capped, written to a temp file and always deleted in `finally`. Business logic lives in `services/query_service.py`, not here.
