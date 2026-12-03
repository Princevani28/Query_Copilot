# db/ - persistence clients

- `session.py` - two async SQLAlchemy engines with pool sizing, `pool_pre_ping`, recycling. The **target** engine sets `default_transaction_read_only=on` and a statement timeout server-side.
- `models.py` - `User`, `ChatHistory` (masked questions), `AuditLog` (hash of masked question, session-linked). Tables are created with `create_all` at startup; startup adds/backfills the audit session column for existing databases. Use Alembic for real deployments.
- `redis.py` - Redis client factory (schema cache, answer cache, history window, rate-limit counters).
