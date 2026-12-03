"""Strictly-typed tools (Pydantic arg schemas) used by agents: schema, validator, cache lookup, EXPLAIN dry-run."""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.agents.deps import AgentDeps
from app.core.dialects import sqlglot_name
from app.guardrails.general_validator import validate_general_sql
from app.guardrails.python_validator import validate_python
from app.guardrails.sql_validator import validate_sql
from app.services.schema_service import build_context


class SchemaInput(BaseModel):
    question: str = Field(max_length=4000)
    role: str = Field(max_length=32)


class ValidateInput(BaseModel):
    code: str = Field(max_length=20000)
    kind: Literal["sql", "python"]
    role: str = Field(max_length=32)
    schema_map: dict[str, list[str]] = Field(default_factory=dict)
    query_mode: Literal["general", "database"] = "database"
    dialect: str = Field(default="postgresql", max_length=16)


class CacheLookupInput(BaseModel):
    question: str = Field(max_length=4000)
    intent: Literal["SQL", "PYTHON_CODE"]
    role: str = Field(max_length=32)
    schema_version: str = Field(max_length=64)


class ExplainInput(BaseModel):
    sql: str = Field(max_length=20000)


def build_tools(d: AgentDeps) -> dict[str, StructuredTool]:
    """Create the tool set bound to the given dependencies."""

    async def schema_introspect(question: str, role: str) -> dict[str, Any]:
        snap = await d.schema.get_snapshot()
        ctx, warns, denied = build_context(question, snap, d.policy.role(role))
        return {"context": ctx, "version": snap.version, "schema_map": snap.column_map(), "warnings": warns, "denied": denied}

    async def validate(
        code: str,
        kind: str,
        role: str,
        schema_map: dict[str, list[str]],
        query_mode: str = "database",
        dialect: str = "postgresql",
    ) -> dict[str, Any]:
        gen = d.policy.general
        if query_mode == "general":
            if kind == "sql":
                return validate_general_sql(
                    code, sqlglot_name(dialect), set(gen.allowed_statements), gen.max_query_chars
                ).to_dict()
            return validate_python(
                code, {}, d.policy.role(role), d.policy.limits, d.policy.python, dialect=dialect, general=gen
            ).to_dict()
        schema = {t: set(cols) for t, cols in schema_map.items()}
        rp = d.policy.role(role)
        if kind == "sql":
            return validate_sql(code, schema, rp, d.policy.limits).to_dict()
        return validate_python(code, schema, rp, d.policy.limits, d.policy.python).to_dict()

    async def cache_lookup(question: str, intent: str, role: str, schema_version: str) -> dict[str, Any] | None:
        key = d.cache.key(question, intent, role, schema_version, d.policy.version)
        return await d.cache.get(key)

    async def explain_dry_run(sql: str) -> list[str]:
        return await d.schema.explain(sql)

    mk = StructuredTool.from_function
    return {
        "schema": mk(
            coroutine=schema_introspect,
            name="schema_introspect",
            args_schema=SchemaInput,
            description="Role-filtered minimal schema context for a question.",
        ),
        "validate": mk(
            coroutine=validate,
            name="validate_output",
            args_schema=ValidateInput,
            description="Deterministic validation of generated SQL or Python.",
        ),
        "cache": mk(
            coroutine=cache_lookup,
            name="cache_lookup",
            args_schema=CacheLookupInput,
            description="Look up a previously validated answer.",
        ),
        "explain": mk(
            coroutine=explain_dry_run,
            name="explain_dry_run",
            args_schema=ExplainInput,
            description="EXPLAIN-only dry run (never executes the query).",
        ),
    }
