"""SQL dialects supported in General mode: UI/API name -> (sqlglot dialect, display label)."""

from __future__ import annotations

from typing import Literal

Dialect = Literal["postgresql", "mysql", "sqlite", "sqlserver", "oracle", "bigquery", "snowflake", "duckdb"]

DIALECTS: dict[str, tuple[str, str]] = {
    "postgresql": ("postgres", "PostgreSQL"),
    "mysql": ("mysql", "MySQL / MariaDB"),
    "sqlite": ("sqlite", "SQLite"),
    "sqlserver": ("tsql", "SQL Server (T-SQL)"),
    "oracle": ("oracle", "Oracle"),
    "bigquery": ("bigquery", "BigQuery"),
    "snowflake": ("snowflake", "Snowflake"),
    "duckdb": ("duckdb", "DuckDB"),
}


def sqlglot_name(dialect: str) -> str:
    return DIALECTS.get(dialect, DIALECTS["postgresql"])[0]


def label(dialect: str) -> str:
    return DIALECTS.get(dialect, DIALECTS["postgresql"])[1]
