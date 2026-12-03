"""Safe SQL preview and isolated Python execution orchestration."""

from __future__ import annotations

import ast
import json
import time
from typing import Any

import httpx
import structlog
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import Settings
from app.core.dialects import sqlglot_name
from app.core.errors import ApiError
from app.core.policy import Policy
from app.core.security import CurrentUser
from app.guardrails.general_validator import validate_general_sql
from app.guardrails.python_validator import validate_python
from app.guardrails.sql_validator import SchemaMap, validate_sql
from app.services.audit import AuditService
from app.services.schema_service import SchemaService, SchemaSnapshot

_SQL_READERS = {"read_sql", "read_sql_query"}
_MAX_DB_QUERIES = 5
_MAX_DATA_BYTES = 500_000
_MAX_SOURCE_CHARS = 20_000
_MAX_OUTPUT_CHARS = 32_000
_log = structlog.get_logger(__name__)


def _call_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _python_database_queries(source: str) -> list[str]:
    """Extract only literal SQL passed to pandas read_sql helpers."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(f"Python syntax error: {exc.msg} (line {exc.lineno}).") from exc

    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    bindings[target.id] = node.value.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            bindings[node.target.id] = node.value.value

    def literal(node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return bindings.get(node.id)
        if isinstance(node, ast.Call) and _call_name(node.func) == "text" and node.args:
            return literal(node.args[0])
        return None

    queries: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node.func) not in _SQL_READERS:
            continue
        query_arg = (
            node.args[0]
            if node.args
            else next((kw.value for kw in node.keywords if kw.arg in {"sql", "sql_query", "query"}), None)
        )
        query = literal(query_arg) if query_arg is not None else None
        if not query:
            raise ValueError("Database reads must use a literal SQL query through pandas.read_sql.")
        query = query.strip()
        if query not in queries:
            queries.append(query)

    if len(queries) > _MAX_DB_QUERIES:
        raise ValueError(f"Python execution allows at most {_MAX_DB_QUERIES} database reads.")
    return queries


def _validation_schema(snapshot: SchemaSnapshot) -> SchemaMap:
    return {table: set(columns) for table, columns in snapshot.column_map().items()}


class ExecutionService:
    def __init__(
        self,
        settings: Settings,
        policy: Policy,
        schema: SchemaService,
        target_engine: AsyncEngine,
        audit: AuditService,
        model_id: str,
    ) -> None:
        self.settings = settings
        self.policy = policy
        self.schema = schema
        self.target_engine = target_engine
        self.audit = audit
        self.model_id = model_id

    async def _record(
        self,
        *,
        request_id: str,
        session_id: str,
        user: CurrentUser,
        code: str,
        decision: str,
        valid: bool,
        reason: str | None,
        latency_ms: int,
        intent: str,
    ) -> None:
        await self.audit.record(
            request_id=request_id,
            session_id=session_id,
            user_id=user.id,
            role=user.role,
            input_mode="text",
            masked_question=code,
            intent=intent,
            decision=decision,
            validator_ok=valid,
            blocked_reason=reason,
            pii_types=[],
            retries=0,
            cache_hit=False,
            model_id=self.model_id,
            prompt_version=self.settings.prompt_version,
            policy_version=self.policy.version,
            latency_ms=latency_ms,
        )

    async def preview_sql(
        self,
        *,
        code: str,
        query_mode: str,
        dialect: str,
        session_id: str,
        request_id: str,
        user: CurrentUser,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        if query_mode == "general":
            report = validate_general_sql(
                code,
                sqlglot_name(dialect),
                set(self.policy.general.allowed_statements),
                self.policy.general.max_query_chars,
            )
        else:
            snapshot = await self.schema.get_snapshot()
            report = validate_sql(
                code,
                _validation_schema(snapshot),
                self.policy.role(user.role),
                self.policy.limits,
            )

        reason = "; ".join(report.errors) if report.errors else None
        await self._record(
            request_id=request_id,
            session_id=session_id,
            user=user,
            code=code,
            decision="sql_preview_valid" if report.valid else "sql_preview_rejected",
            valid=report.valid,
            reason=reason,
            latency_ms=int((time.perf_counter() - started) * 1000),
            intent="SQL",
        )
        return {
            "valid": report.valid,
            "executed": False,
            "preview": report.sanitized if report.valid else None,
            "errors": report.errors,
            "warnings": report.warnings,
            "request_id": request_id,
        }

    async def run_python(
        self,
        *,
        code: str,
        query_mode: str,
        dialect: str,
        session_id: str,
        request_id: str,
        user: CurrentUser,
    ) -> dict[str, Any]:
        if len(code) > _MAX_SOURCE_CHARS:
            raise ApiError(413, "python_too_large", "Python code exceeds the execution size limit.")

        started = time.perf_counter()
        role = self.policy.role(user.role)
        snapshot = await self.schema.get_snapshot() if query_mode == "database" else None
        schema_map = _validation_schema(snapshot) if snapshot else {}
        report = validate_python(
            code,
            schema_map,
            role,
            self.policy.limits,
            self.policy.python,
            dialect=sqlglot_name(dialect) if query_mode == "general" else None,
            general=self.policy.general,
        )
        if not report.valid:
            reason = "; ".join(report.errors)
            await self._record(
                request_id=request_id,
                session_id=session_id,
                user=user,
                code=code,
                decision="python_rejected",
                valid=False,
                reason=reason,
                latency_ms=int((time.perf_counter() - started) * 1000),
                intent="PYTHON_CODE",
            )
            raise ApiError(422, "unsafe_python", reason)

        try:
            queries = _python_database_queries(code)
        except ValueError as exc:
            reason = str(exc)
            await self._record(
                request_id=request_id,
                session_id=session_id,
                user=user,
                code=code,
                decision="python_rejected",
                valid=False,
                reason=reason,
                latency_ms=int((time.perf_counter() - started) * 1000),
                intent="PYTHON_CODE",
            )
            raise ApiError(422, "unsupported_python_database_access", reason) from exc

        datasets: dict[str, dict[str, Any]] = {}
        if queries:
            if snapshot is None:
                snapshot = await self.schema.get_snapshot()
                schema_map = _validation_schema(snapshot)
            for query in queries:
                sql_report = validate_sql(query, schema_map, role, self.policy.limits)
                if not sql_report.valid or not sql_report.sanitized:
                    reason = "; ".join(sql_report.errors) or "The database query could not be validated."
                    await self._record(
                        request_id=request_id,
                        session_id=session_id,
                        user=user,
                        code=code,
                        decision="python_database_query_rejected",
                        valid=False,
                        reason=reason,
                        latency_ms=int((time.perf_counter() - started) * 1000),
                        intent="PYTHON_CODE",
                    )
                    raise ApiError(422, "unsafe_database_query", reason)
                try:
                    async with self.target_engine.connect() as conn:
                        result = await conn.execute(text(sql_report.sanitized))
                        rows = result.mappings().fetchmany(self.policy.limits.max_rows + 1)
                        if len(rows) > self.policy.limits.max_rows:
                            raise ApiError(422, "database_result_too_large", "The database result exceeds the row limit.")
                        datasets[query] = {
                            "columns": list(result.keys()),
                            "rows": jsonable_encoder([dict(row) for row in rows]),
                        }
                except SQLAlchemyError as exc:
                    _log.warning("python_bridge_query_failed", request_id=request_id, error=type(exc).__name__)
                    raise ApiError(422, "database_query_failed", "The approved database query could not be completed.") from exc

        payload = {"code": code, "datasets": datasets}
        if len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) > _MAX_DATA_BYTES:
            raise ApiError(413, "python_database_result_too_large", "The Python database result exceeds the transfer limit.")

        try:
            async with httpx.AsyncClient(timeout=self.settings.python_execution_timeout_s + 8) as client:
                response = await client.post(
                    f"{self.settings.python_runner_url.rstrip('/')}/execute",
                    json=payload,
                    headers={"X-Runner-Key": self.settings.python_runner_api_key.get_secret_value()},
                )
                response.raise_for_status()
                result = response.json()
                if not isinstance(result, dict):
                    raise ValueError("The isolated Python runner returned an invalid response.")
                if not all(key in result for key in ("stdout", "stderr", "error", "timed_out", "duration_ms")):
                    raise ValueError("The isolated Python runner returned an incomplete response.")
        except (httpx.HTTPError, ValueError) as exc:
            _log.error("python_runner_unavailable", request_id=request_id, error=type(exc).__name__)
            raise ApiError(503, "python_runner_unavailable", "The isolated Python runner is unavailable.") from exc

        result["stdout"] = str(result.get("stdout", ""))[:_MAX_OUTPUT_CHARS]
        result["stderr"] = str(result.get("stderr", ""))[:_MAX_OUTPUT_CHARS]
        result["request_id"] = request_id
        runner_error = result.get("error")
        decision = (
            "python_execution_timeout"
            if result.get("timed_out")
            else "python_execution_error" if runner_error else "python_executed"
        )
        await self._record(
            request_id=request_id,
            session_id=session_id,
            user=user,
            code=code,
            decision=decision,
            valid=True,
            reason=str(runner_error)[:500] if runner_error else None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            intent="PYTHON_CODE",
        )
        return result
