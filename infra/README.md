# infra/

Infrastructure that is not application code.

| Path | Feature |
|---|---|
| `postgres/` | Postgres image with roles, databases, demo data and read-only grants baked in |

Redis uses the stock `redis:7-alpine` image configured in `docker-compose.yml` (AOF persistence, 256 MB LRU cap), so it needs no Dockerfile.
