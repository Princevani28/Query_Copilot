# Postgres with the QueryCopilot bootstrap baked in (roles, databases, demo data, read-only grants).
FROM postgres:16-alpine
COPY init.sh /docker-entrypoint-initdb.d/10-init.sh
COPY sales_seed.sql /seed/sales_seed.sql
RUN chmod +x /docker-entrypoint-initdb.d/10-init.sh
