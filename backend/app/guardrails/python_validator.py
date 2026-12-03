"""Deterministic AST validator for Python before it is sent to the isolated runner."""

from __future__ import annotations

import ast
import re

from app.core.dialects import sqlglot_name
from app.core.policy import GeneralPolicy, Limits, PythonPolicy, RolePolicy
from app.guardrails.general_validator import validate_general_sql
from app.guardrails.sql_validator import SchemaMap, ValidationReport, validate_sql

_BLOCKED_IMPORT_ROOTS = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "pathlib",
    "ctypes",
    "pickle",
    "marshal",
    "importlib",
    "builtins",
    "requests",
    "urllib",
    "http",
    "ftplib",
    "smtplib",
    "asyncio",
    "threading",
    "multiprocessing",
    "tempfile",
    "glob",
    "signal",
    "inspect",
    "code",
    "codeop",
    "pty",
    "telnetlib",
    "webbrowser",
    "httpx",
}
_BLOCKED_CALLS = {
    "eval",
    "exec",
    "compile",
    "open",
    "__import__",
    "input",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
    "breakpoint",
    "exit",
    "quit",
    "memoryview",
}
# writes / process access: always blocked
_BLOCKED_ATTRS = {
    "to_csv",
    "to_excel",
    "to_pickle",
    "to_sql",
    "to_parquet",
    "to_feather",
    "to_hdf",
    "to_clipboard",
    "to_stata",
    "to_orc",
    "tofile",
    "savetxt",
    "save",
    "dump",
    "system",
    "popen",
    "spawn",
    "fork",
    "read_pickle",
    "read_clipboard",
    "read_hdf",
    "load",
}
# file readers: blocked in database mode; in general mode allowed only for local string-literal paths (never URLs)
_READ_ATTRS = {
    "read_csv",
    "read_excel",
    "read_json",
    "read_html",
    "read_parquet",
    "read_xml",
    "read_feather",
    "read_table",
    "read_fwf",
}
_SQL_LIKE = re.compile(r"^\s*(select|with|insert|update|delete|drop|alter|truncate|create|grant|merge|copy)\b", re.I)
_SQL_CALLS = {"text", "read_sql", "read_sql_query", "execute", "executemany", "exec_driver_sql"}


def _embedded_sql_strings(tree: ast.AST) -> set[ast.Constant]:
    """Find SQL-looking string literals passed directly or by name to SQL helpers."""
    names: set[str] = set()
    strings: set[ast.Constant] = set()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        fn = node.func
        call_name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
        if call_name not in _SQL_CALLS:
            continue
        query = node.args[0]
        if isinstance(query, ast.Name):
            names.add(query.id)
        else:
            strings.update(child for child in ast.walk(query) if isinstance(child, ast.Constant) and isinstance(child.value, str))

    if names:
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Constant):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if isinstance(node.value.value, str) and any(
                    isinstance(target, ast.Name) and target.id in names for target in targets
                ):
                    strings.add(node.value)

    return strings


def validate_python(
    code: str,
    schema: SchemaMap,
    role: RolePolicy,
    limits: Limits,
    py: PythonPolicy,
    *,
    dialect: str | None = None,
    general: GeneralPolicy | None = None,
) -> ValidationReport:
    """AST-scan generated code. Embedded SQL strings are validated too.

    General mode (`dialect` given): non-blocked imports are allowed, embedded SQL is checked with the general validator
    in that dialect, and pandas file readers are allowed for local string-literal paths. Database mode: imports must be
    allow-listed and embedded SQL must pass the schema/role validator.
    """
    src = (code or "").strip("\n")
    if not src.strip():
        return ValidationReport(False, ["Empty code."])
    if len(src.splitlines()) > py.max_lines:
        return ValidationReport(False, [f"Code exceeds {py.max_lines} lines."])
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return ValidationReport(False, [f"Python syntax error: {e.msg} (line {e.lineno})."])

    gen = general or GeneralPolicy()
    allowed = {m.split(".")[0] for m in py.allowed_imports}
    general_mode = dialect is not None
    errors: list[str] = []
    warnings: list[str] = []
    embedded_sql = _embedded_sql_strings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                root = a.name.split(".")[0]
                if root in _BLOCKED_IMPORT_ROOTS or (not general_mode and root not in allowed):
                    errors.append(f"Import of '{a.name}' is not allowed.")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if node.level or root in _BLOCKED_IMPORT_ROOTS or (not general_mode and root not in allowed):
                errors.append(f"Import from '{node.module or '.'}' is not allowed.")
            if any(a.name == "*" for a in node.names):
                errors.append("Wildcard imports are not allowed.")
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in _BLOCKED_CALLS:
                errors.append(f"Call to '{fn.id}()' is not allowed.")
            if isinstance(fn, ast.Attribute) and fn.attr in _BLOCKED_ATTRS:
                errors.append(f"Call to '.{fn.attr}()' is not allowed (file/network/system access).")
            if isinstance(fn, ast.Attribute) and fn.attr in _READ_ATTRS:
                first = node.args[0] if node.args else None
                ok_path = (
                    dialect is not None
                    and gen.allow_local_file_reads
                    and isinstance(first, ast.Constant)
                    and isinstance(first.value, str)
                    and "://" not in first.value
                )
                if not ok_path:
                    errors.append(f"Call to '.{fn.attr}()' is not allowed (only local string-literal paths in General mode).")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr != "__name__":
                errors.append(f"Access to dunder attribute '{node.attr}' is not allowed.")
        elif isinstance(node, ast.Name):
            if node.id in {"__builtins__", "__loader__", "__spec__"}:
                errors.append(f"Use of '{node.id}' is not allowed.")
        elif (
            isinstance(node, ast.Constant)
            and node in embedded_sql
            and isinstance(node.value, str)
            and _SQL_LIKE.match(node.value)
        ):
            if dialect is not None:
                rep = validate_general_sql(node.value, sqlglot_name(dialect), set(gen.allowed_statements), gen.max_query_chars)
            else:
                rep = validate_sql(node.value, schema, role, limits)
            errors.extend(f"Embedded SQL: {e}" for e in rep.errors)
            warnings.extend(rep.warnings)

    if errors:
        return ValidationReport(False, sorted(set(errors)), warnings)
    warnings.append("Code is displayed only; it is never executed by this service.")
    return ValidationReport(True, [], sorted(set(warnings)), src)
