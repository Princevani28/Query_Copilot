"""Policy file loader + per-role access model (RBAC with table/column allow-lists and row filters)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class Limits(BaseModel):
    """Validator limits."""

    max_rows: int = 1000
    max_query_chars: int = 4000
    max_select_nodes: int = 6
    max_joins: int = 5
    allow_set_operations: bool = False


class PythonPolicy(BaseModel):
    """Python code guardrail settings."""

    max_lines: int = 120
    allowed_imports: list[str] = Field(default_factory=lambda: ["pandas", "numpy", "sqlalchemy"])


class GeneralPolicy(BaseModel):
    """General mode (no connected database during generation): permitted SQL statement types."""

    allowed_statements: list[str] = Field(default_factory=lambda: ["select"])  # select|insert|update|delete|create
    max_query_chars: int = 8000
    max_schema_hint_chars: int = 4000
    allow_local_file_reads: bool = True  # pandas.read_csv("local.csv") style code (URLs are always blocked)


class _RoleModel(BaseModel):
    tables: str | dict[str, str | list[str]]
    row_filters: dict[str, str] = Field(default_factory=dict)


class _PolicyModel(BaseModel):
    version: str
    limits: Limits = Limits()
    python: PythonPolicy = PythonPolicy()
    general: GeneralPolicy = GeneralPolicy()
    roles: dict[str, _RoleModel]


@dataclass(frozen=True)
class RolePolicy:
    """Effective permissions of one role. `tables[t] is None` means every column of `t`."""

    name: str
    all_tables: bool = False
    tables: dict[str, frozenset[str] | None] = field(default_factory=dict)
    row_filters: dict[str, str] = field(default_factory=dict)

    def table_allowed(self, table: str) -> bool:
        return self.all_tables or table in self.tables

    def column_allowed(self, table: str, column: str) -> bool:
        if self.all_tables:
            return True
        cols = self.tables.get(table)
        return table in self.tables and (cols is None or column in cols)

    def unrestricted(self, table: str) -> bool:
        """True if the role may see every column of the table (so `SELECT *` is safe)."""
        return self.all_tables or (table in self.tables and self.tables[table] is None)


@dataclass(frozen=True)
class Policy:
    """Parsed policy document."""

    version: str
    limits: Limits
    python: PythonPolicy
    roles: dict[str, RolePolicy]
    general: GeneralPolicy = field(default_factory=GeneralPolicy)

    def role(self, name: str) -> RolePolicy:
        """Return the role policy; unknown roles get *no* access (deny by default)."""
        return self.roles.get(name, RolePolicy(name=name))


def load_policy(path: str | Path) -> Policy:
    """Load and validate the YAML policy file."""
    raw: dict[str, Any] = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    model = _PolicyModel.model_validate(raw)
    roles: dict[str, RolePolicy] = {}
    for name, r in model.roles.items():
        if r.tables == "*":
            roles[name] = RolePolicy(name, all_tables=True, row_filters=r.row_filters)
            continue
        if isinstance(r.tables, str):
            raise ValueError(f"role {name}: tables must be '*' or a mapping")
        tables = {
            t.lower(): None if cols == "*" else frozenset(c.lower() for c in cols)  # type: ignore[union-attr]
            for t, cols in r.tables.items()
        }
        roles[name] = RolePolicy(name, tables=tables, row_filters={k.lower(): v for k, v in r.row_filters.items()})
    return Policy(model.version, model.limits, model.python, roles, model.general)
