#!/bin/bash
# Runs once on first start of the Postgres container (docker-entrypoint-initdb.d).
# Creates: app DB (read-write role) and the demo "sales" DB (READ-ONLY role used for introspection).
set -euo pipefail
: "${APP_DB_PASSWORD:?}" "${RO_DB_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE qc_app LOGIN PASSWORD '${APP_DB_PASSWORD}';
CREATE ROLE qc_readonly LOGIN PASSWORD '${RO_DB_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE querycopilot OWNER qc_app;
CREATE DATABASE sales;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname sales -f /seed/sales_seed.sql

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname sales <<SQL
REVOKE ALL ON DATABASE sales FROM PUBLIC;
GRANT CONNECT ON DATABASE sales TO qc_readonly;
GRANT USAGE ON SCHEMA public TO qc_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO qc_readonly;
ALTER ROLE qc_readonly SET default_transaction_read_only = on;
ALTER ROLE qc_readonly SET statement_timeout = '5s';
SQL
