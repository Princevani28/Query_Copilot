"""Deterministic SQL validator (no LLM). SELECT-only allow-list built on sqlglot's AST.

Enforces: single SELECT statement, no comments / set operations / DML / DDL, no system catalogs or
dangerous functions, tables+columns must exist AND be permitted for the role, row-level filters,
enforced LIMIT, and a complexity cap.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError

from app.core.policy import Limits, RolePolicy

SchemaMap = dict[str, set[str]]  # table -> lowercase column names

_COMMENT_RE = re.compile(r"--|/\*|\*/")
_FORBIDDEN_NODE_NAMES = (
    "Insert",
    "Update",
    "Delete",
    "Drop",
    "Alter",
    "Create",
    "Command",
    "Merge",
    "TruncateTable",
    "Grant",
    "Revoke",
    "Set",
    "Use",
    "Copy",
    "Into",
    "Commit",
    "Rollback",
    "Transaction",
    "Pragma",
    "LoadData",
    "Attach",
    "Detach",
    "Show",
    "Describe",
)
_FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NODE_NAMES if hasattr(exp, n))
_SET_OPS = tuple(getattr(exp, n) for n in ("Union", "Intersect", "Except") if hasattr(exp, n))
_BLOCKED_FUNCS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "lo_import",
    "lo_export",
    "dblink",
    "dblink_exec",
    "current_setting",
    "set_config",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "query_to_xml",
    "xpath",
    "copy",
    "load_file",
}
_BLOCKED_FUNC_PREFIXES = ("pg_", "lo_", "dblink")
_SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}


@dataclass
class ValidationReport:
    """Validator output; serialisable into LangGraph state."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sanitized: str | None = None
    tables: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fail(*errors: str) -> ValidationReport:
    return ValidationReport(valid=False, errors=list(errors))


def _func_name(f: exp.Func) -> str:
    if isinstance(f, exp.Anonymous):
        return str(f.name).lower()
    return str(f.sql_name()).lower()


def _enforce_limit(stmt: exp.Select, max_rows: int, warnings: list[str]) -> None:
    lim = stmt.args.get("limit")
    if lim is not None:
        val = lim.expression
        if isinstance(val, exp.Literal) and val.is_int and int(val.this) <= max_rows:
            return
        warnings.append(f"LIMIT was lowered to the maximum of {max_rows} rows.")
    else:
        warnings.append(f"LIMIT {max_rows} was added automatically.")
    stmt.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))


def validate_sql(sql: str, schema: SchemaMap, role: RolePolicy, limits: Limits) -> ValidationReport:
    """Validate (and rewrite) a generated SQL string. Returns a report with `sanitized` SQL when valid."""
    raw = (sql or "").strip()
    if not raw:
        return _fail("Empty SQL.")
    if len(raw) > limits.max_query_chars:
        return _fail(f"Query exceeds {limits.max_query_chars} characters.")
    if _COMMENT_RE.search(raw):
        return _fail("SQL comments are not allowed.")
    try:
        stmts = [s for s in sqlglot.parse(raw, read="postgres") if s is not None]
    except (ParseError, TokenError) as e:
        return _fail(f"SQL could not be parsed: {str(e).splitlines()[0]}")
    if len(stmts) != 1:
        return _fail("Exactly one statement is allowed (stacked queries are blocked).")
    stmt = stmts[0]
    if not isinstance(stmt, exp.Select):
        return _fail(f"Only SELECT statements are allowed (got {type(stmt).__name__}).")

    errors: list[str] = []
    warnings: list[str] = []

    bad = stmt.find(*_FORBIDDEN_NODES) if _FORBIDDEN_NODES else None
    if bad is not None:
        errors.append(f"Forbidden SQL construct: {type(bad).__name__}.")
    if not limits.allow_set_operations and _SET_OPS and stmt.find(*_SET_OPS) is not None:
        errors.append("UNION / INTERSECT / EXCEPT are not allowed.")
    if stmt.args.get("into") is not None:
        errors.append("SELECT ... INTO is not allowed.")
    if stmt.args.get("locks"):
        errors.append("Row locking clauses (FOR UPDATE/SHARE) are not allowed.")

    for f in stmt.find_all(exp.Func):
        name = _func_name(f)
        if name in _BLOCKED_FUNCS or name.startswith(_BLOCKED_FUNC_PREFIXES):
            errors.append(f"Function '{name}' is not allowed.")

    selects = list(stmt.find_all(exp.Select))
    if len(selects) > limits.max_select_nodes:
        errors.append(f"Query too complex (> {limits.max_select_nodes} SELECT blocks).")
    if len(list(stmt.find_all(exp.Join))) > limits.max_joins:
        errors.append(f"Too many joins (> {limits.max_joins}).")

    # ---- tables ----
    cte_names = {str(c.alias_or_name).lower() for c in stmt.find_all(exp.CTE)}
    alias_to_table: dict[str, str] = {}
    real_tables: set[str] = set()
    for t in stmt.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            errors.append("Table-valued functions are not allowed.")
            continue
        name = t.name.lower()
        db = str(t.args["db"].name).lower() if t.args.get("db") else ""
        if db in _SYSTEM_SCHEMAS or name.startswith("pg_"):
            errors.append("Access to system catalogs is not allowed.")
            continue
        if db and db != "public":
            errors.append("Schema-qualified table names are not allowed (other than public).")
            continue
        if name in cte_names and not db:
            continue
        if name not in schema or not role.table_allowed(name):
            errors.append(f"Table '{name}' does not exist or is not permitted for your role.")
            continue
        real_tables.add(name)
        alias_to_table[str(t.alias_or_name).lower()] = name

    # ---- columns ----
    derived = bool(cte_names) or any(isinstance(n, exp.Subquery) for n in stmt.walk())
    out_aliases = {str(a.alias).lower() for a in stmt.find_all(exp.Alias)}
    for star in stmt.find_all(exp.Star):
        if isinstance(star.parent, exp.Count):
            continue
        blocked = sorted(t for t in real_tables if not role.unrestricted(t))
        if blocked:
            errors.append(f"SELECT * is not permitted on {', '.join(blocked)}; list allowed columns explicitly.")
    for col in stmt.find_all(exp.Column):
        if isinstance(col.this, exp.Star):
            continue
        cname, qual = col.name.lower(), col.table.lower()
        if qual:
            tbl = alias_to_table.get(qual)
            if tbl is None:
                continue  # alias of a CTE / derived table; cannot be resolved statically
            if cname not in schema[tbl] or not role.column_allowed(tbl, cname):
                errors.append(f"Column '{tbl}.{cname}' does not exist or is not permitted for your role.")
            continue
        holders = [t for t in real_tables if cname in schema[t]]
        if holders:
            if not any(role.column_allowed(t, cname) for t in holders):
                errors.append(f"Column '{cname}' does not exist or is not permitted for your role.")
        elif cname not in out_aliases and not derived and real_tables:
            errors.append(f"Column '{cname}' does not exist or is not permitted for your role.")

    if errors:
        return ValidationReport(False, sorted(set(errors)), warnings, None, sorted(real_tables))

    # ---- rewrites: row-level filters + LIMIT ----
    for t in list(stmt.find_all(exp.Table)):
        name = t.name.lower()
        flt = role.row_filters.get(name)
        if not flt or name not in real_tables or (name in cte_names and not t.args.get("db")):
            continue
        sel = t.find_ancestor(exp.Select)
        if sel is None:
            continue
        cond = sqlglot.condition(flt, dialect="postgres")
        for c in cond.find_all(exp.Column):
            if not c.table:
                c.set("table", exp.to_identifier(str(t.alias_or_name)))
        sel.where(cond, copy=False)
        warnings.append(f"Row-level filter applied on '{name}'.")
    _enforce_limit(stmt, limits.max_rows, warnings)

    if any(isinstance(n, exp.Literal) and n.is_string for n in stmt.walk()):
        warnings.append("Query contains literal values; prefer bound parameters when embedding in an application.")

    return ValidationReport(True, [], sorted(set(warnings)), stmt.sql(dialect="postgres", pretty=True), sorted(real_tables))
