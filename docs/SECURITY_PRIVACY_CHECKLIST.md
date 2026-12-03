# Security & Privacy Checklist

Legend: ✅ implemented and covered by tests · 🟡 implemented, not tested in CI · ⬜ you must do this for production

## Safety decisions are deterministic
- ✅ All allow/deny decisions use regex, sqlglot AST and Python `ast`. The LLM never judges safety.
- ✅ INVALID / blocked requests never reach the LLM (`test_injection_never_reaches_llm`, `test_off_topic_is_invalid...`).
- ✅ Self-correction is bounded (`MAX_RETRIES`) and the supervisor has a hard step cap (`MAX_GRAPH_STEPS`).

## SQL
- ✅ Single `SELECT` only; DML/DDL/GRANT/COPY/SET, stacked queries, comments, UNION/INTERSECT/EXCEPT blocked.
- ✅ System catalogs, schema-qualified names, table functions, `pg_*`/`lo_*`/`dblink` functions blocked.
- ✅ Tables and columns must exist **and** be allowed for the caller's role; `SELECT *` blocked on restricted tables.
- ✅ Row-level filters AND-ed into every SELECT touching a filtered table (incl. subqueries/CTEs); OR precedence is parenthesised.
- ✅ `LIMIT` injected/lowered to `max_rows`; complexity caps (SELECT blocks, joins).
- ✅ SQL preview validates and normalizes without executing. Any connected-database Python reads are separately checked against the read-only role and row filters.
- ✅ Error messages do not reveal whether a forbidden table/column exists.
- ⬜ If you later *execute* queries: use the read-only role, bind parameters, cap rows server-side, and add per-role statement timeouts.

## Python code
- ✅ AST scan: blocked imports/calls, risky dunder access, and file/network write methods.
- ✅ SQL passed through pandas read helpers is validated with the SQL validator and executed only by the backend read-only bridge; database credentials are never sent to the runner.
- ✅ Python runs in a fresh container with no network, read-only root filesystem, non-root user, dropped capabilities, Docker's default seccomp profile, no-new-privileges, memory/CPU/process limits, and a wall-clock timeout.
- ✅ The runner controller is not attached to the database network; only it can access the Docker socket. The default stack keeps it on an internal network; the `make dev` override uses a separate host-published bridge with outbound access. Spawned sandboxes remain network-disabled. Use a random `PYTHON_RUNNER_API_KEY` in production.

## Input / output guardrails
- ✅ Injection/jailbreak heuristics, delimiter-escape stripping, zero-width/NFKC normalisation, length, control chars, script allow-list. 🟡 Optional HF classifier.
- ✅ PII masked (email, card+Luhn, SSN, Aadhaar, phone, IPv4) before logging, caching, history and LLM calls.
- ✅ Output scan for secrets (AWS/HF/OpenAI-style keys, JWTs, private keys, DSNs with passwords), PII, and policy strings.
- ⬜ Heuristics are bypassable by a determined attacker; they are defence-in-depth. Validators + RBAC + read-only DB are the real controls.

## AuthN / AuthZ / abuse
- ✅ JWT (HS256, expiry required), bcrypt, constant-time-ish login. ✅ RBAC from `policy.yaml` (deny by default for unknown roles).
- ✅ Rate limits per user and per IP (Redis), stricter limit on login. ⬜ Add account lockout / MFA / SSO for production.
- ⬜ Rotate `JWT_SECRET`; consider RS256 + short-lived tokens + refresh. Frontend keeps the token in `sessionStorage` (XSS trade-off) – prefer httpOnly cookies + CSRF protection if you can.
- ✅ Prod refuses to start with default secret, demo users, or mock LLM.
- ✅ Prod refuses to start with a default Python runner API key.

## Governance
- ✅ Audit row per request: request_id, user, role, intent, decision, validator result, blocked reason, retries, cache hit, model id, prompt version, policy version, latency. Raw questions are **not** stored (SHA-256 of masked text only).
- ✅ Policy file versioned (`policy.yaml: version`) and recorded in audit; prompt version in settings; model id recorded.
- ✅ Red-team corpus in `backend/tests/redteam/payloads.py` runs in CI.
- ⬜ Add an offline evaluation set (question → expected SQL / result equivalence) to track model quality across `prompt_version`/model changes.

## Privacy / GDPR-style
- ✅ Data minimisation: only table/column names+types of *permitted* tables reach the LLM – never rows.
- ✅ `DELETE /api/v1/history` erases chat history (Postgres + Redis) and pseudonymises audit rows (`user_id → "erased"`).
- ✅ Retention job purges history and audit older than `AUDIT_RETENTION_DAYS`.
- ✅ Consent notice shown on the login screen. ⬜ Add a recorded consent flag + privacy policy link for your jurisdiction.
- ✅ Audio is written to a temp file, transcribed, and deleted immediately; never stored.
- ✅ No user data is used for training. ⬜ If you use a third-party LLM endpoint (HF serverless), review its data-processing terms; prefer a self-hosted endpoint via `HF_BASE_URL` for sensitive schemas.
- ⬜ TLS: terminate HTTPS at a reverse proxy/ingress in front of the `frontend` container (compose here is plain HTTP for local use). Enable disk encryption / managed Postgres encryption at rest and Redis TLS+AUTH.
- ⬜ Secrets: use a secrets manager (Vault / AWS SM / Doppler) instead of `.env` in production.
