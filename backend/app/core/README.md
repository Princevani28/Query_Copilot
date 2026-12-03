# core/ - cross-cutting security

- `security.py` - JWT creation/verification (expiry required), bcrypt hashing, `get_current_user` dependency. Login runs bcrypt even for unknown users to blunt enumeration.
- `policy.py` - loads `policies/policy.yaml` into `Policy`/`RolePolicy` (table/column allow-lists, row filters, limits). Unknown roles get no access.
- `rate_limit.py` - Redis fixed-window limiter per user and per IP (fails open if Redis is down). `X-Forwarded-For` is trusted only when `TRUST_PROXY_HEADERS=true`.
- `dialects.py` - supported SQL dialects (API name -> sqlglot dialect + label).
- `errors.py` - `ApiError` and handlers producing `{"error": {code, message, request_id}}`.
