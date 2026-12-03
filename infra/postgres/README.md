# infra/postgres - database bootstrap

**Feature:** one Postgres server hosting two logical databases with different privileges.

| Database | Role | Purpose |
|---|---|---|
| `querycopilot` | `qc_app` (read-write) | users, chat history, audit log |
| `sales` | `qc_readonly` (SELECT only) | demo business data that users query; schema is introspected from here |

## Files
- `Dockerfile` - extends `postgres:16-alpine`, copies the init script and seed into the image.
- `init.sh` - runs **once**, on an empty data volume. Creates roles/DBs, loads the seed, then applies grants and sets `default_transaction_read_only=on` and `statement_timeout=5s` on the read-only role.
- `sales_seed.sql` - fake, deterministic data: `customers`, `products`, `orders`, `order_items`.

## Build and run alone
```bash
docker build -t qc-postgres infra/postgres
docker run --rm -e POSTGRES_PASSWORD=x -e APP_DB_PASSWORD=a1 -e RO_DB_PASSWORD=r1 -p 5432:5432 qc-postgres
```

## Notes
- Passwords are interpolated into SQL: use alphanumerics only.
- Changing passwords after first start has no effect until the volume is recreated (`make clean`).
- The compose healthcheck turns healthy only after the read-only grants exist, so the backend never races the init.
- To query your own database, skip this folder: set `TARGET_DATABASE_URL` to your DB with a read-only role.
