"""Deterministic validator for General mode (no connected database, any SQL dialect).

Parses with sqlglot in the chosen dialect. Always blocks DROP/ALTER/TRUNCATE/GRANT/COPY/SET/... and stacked statements.
Which statement types may be generated is policy-driven (default: SELECT only). Output is displayed, never executed.
"""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError

from app.guardrails.sql_validator import _BLOCKED_FUNC_PREFIXES, _BLOCKED_FUNCS, ValidationReport, _func_name

_COMMENT_RE = re.compile(r"--|/\*|\*/")
_ALWAYS_BLOCKED_NAMES = (
    "Drop",
    "Alter",
    "TruncateTable",
    "Grant",
    "Revoke",
    "Command",
    "Set",
    "Use",
    "Copy",
    "Merge",
    "Pragma",
    "Commit",
    "Rollback",
    "Transaction",
    "LoadData",
    "Attach",
    "Detach",
)
_ALWAYS_BLOCKED = tuple(getattr(exp, n) for n in _ALWAYS_BLOCKED_NAMES if hasattr(exp, n))
_SET_OPS = tuple(getattr(exp, n) for n in ("Union", "Intersect", "Except") if hasattr(exp, n))
_ROOTS: dict[str, tuple[type[exp.Expression], ...]] = {
    "select": (exp.Select, *_SET_OPS),
    "insert": (exp.Insert,),
    "update": (exp.Update,),
    "delete": (exp.Delete,),
    "create": (exp.Create,),
}


def validate_general_sql(sql: str, dialect: str, allowed: set[str] | frozenset[str], max_chars: int = 8000) -> ValidationReport:
    """Validate SQL for `dialect` (a sqlglot dialect name) against the allowed statement types."""
    raw = (sql or "").strip().rstrip(";").strip()
    if not raw:
        return ValidationReport(False, ["Empty SQL."])
    if len(raw) > max_chars:
        return ValidationReport(False, [f"Query exceeds {max_chars} characters."])
    if _COMMENT_RE.search(raw):
        return ValidationReport(False, ["SQL comments are not allowed. Return the statement without comments."])
    try:
        stmts = [s for s in sqlglot.parse(raw, read=dialect) if s is not None]
    except (ParseError, TokenError) as e:
        return ValidationReport(False, [f"SQL is not valid {dialect} syntax: {str(e).splitlines()[0]}"])
    if len(stmts) != 1:
        return ValidationReport(False, ["Exactly one statement is allowed (stacked queries are blocked)."])
    stmt = stmts[0]

    allowed = {a.lower() for a in allowed} & set(_ROOTS)
    allowed_roots = tuple(t for a in allowed for t in _ROOTS[a])
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(stmt, allowed_roots):
        errors.append(
            f"Statement type {type(stmt).__name__} is not allowed here (allowed: {', '.join(sorted(allowed)) or 'none'})."
        )
    bad = stmt.find(*_ALWAYS_BLOCKED) if _ALWAYS_BLOCKED else None
    if bad is not None:
        errors.append(f"Forbidden SQL construct: {type(bad).__name__}.")
    for kind, node_t in (("insert", exp.Insert), ("update", exp.Update), ("delete", exp.Delete)):
        if kind not in allowed and stmt.find(node_t) is not None:
            errors.append(f"Nested {kind.upper()} is not allowed.")
    if isinstance(stmt, (exp.Update, exp.Delete)) and not stmt.args.get("where"):
        errors.append(f"{type(stmt).__name__.upper()} without a WHERE clause is not allowed.")
    for f in stmt.find_all(exp.Func):
        name = _func_name(f)
        if name in _BLOCKED_FUNCS or name.startswith(_BLOCKED_FUNC_PREFIXES):
            errors.append(f"Function '{name}' is not allowed.")
    if errors:
        return ValidationReport(False, sorted(set(errors)))

    tables = sorted({t.name.lower() for t in stmt.find_all(exp.Table) if isinstance(t.this, exp.Identifier)})
    if isinstance(stmt, exp.Select) and stmt.args.get("limit") is None:
        warnings.append("No LIMIT clause. Add one if the table is large.")
    return ValidationReport(True, [], warnings, raw, tables)
