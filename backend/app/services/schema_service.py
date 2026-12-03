"""Schema introspection (read-only), Redis caching with a content-hash version, and minimal context building."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.policy import RolePolicy

_SNAPSHOT_KEY = "schema:snapshot"


@dataclass
class SchemaSnapshot:
    """tables: table -> {column: data_type}. `version` is a hash of the content (used in cache keys)."""

    tables: dict[str, dict[str, str]]
    version: str

    def column_map(self) -> dict[str, list[str]]:
        return {t: list(cols) for t, cols in self.tables.items()}


def _stem(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


def extract_name_hints(question: str) -> tuple[list[str], list[str]]:
    """Best-effort extraction of user-supplied table / column names ("table orders", "columns id, status")."""
    tables = [m.lower() for m in re.findall(r"\btables?\s+[`\"']?([A-Za-z_]\w*)", question, re.I)]
    cols: list[str] = []
    for m in re.finditer(r"\bcolumns?\s+((?:[`\"']?\w+[`\"']?(?:\s*,\s*|\s+and\s+)?)+)", question, re.I):
        cols += [c.lower() for c in re.findall(r"[A-Za-z_]\w*", m.group(1)) if c.lower() not in {"and", "from", "in", "of"}]
    return tables, cols


class SchemaService:
    """Fetches schema from the target DB (read-only), caches it in Redis, builds role-filtered context."""

    def __init__(self, engine: AsyncEngine, redis: Redis, ttl_s: int, explain_enabled: bool = False) -> None:
        self.engine, self.redis, self.ttl_s, self.explain_enabled = engine, redis, ttl_s, explain_enabled

    async def get_snapshot(self) -> SchemaSnapshot:
        try:
            if cached := await self.redis.get(_SNAPSHOT_KEY):
                d = json.loads(cached)
                return SchemaSnapshot(d["tables"], d["version"])
        except Exception:  # noqa: BLE001 - cache is optional
            pass
        snap = await self._introspect()
        try:
            await self.redis.set(_SNAPSHOT_KEY, json.dumps({"tables": snap.tables, "version": snap.version}), ex=self.ttl_s)
        except Exception:  # noqa: BLE001
            pass
        return snap

    async def invalidate(self) -> None:
        await self.redis.delete(_SNAPSHOT_KEY)

    async def _introspect(self) -> SchemaSnapshot:
        q = text(
            "SELECT c.table_name, c.column_name, c.data_type FROM information_schema.columns c "
            "JOIN information_schema.tables t USING (table_schema, table_name) "
            "WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' "
            "ORDER BY c.table_name, c.ordinal_position"
        )
        tables: dict[str, dict[str, str]] = {}
        async with self.engine.connect() as conn:
            for tname, cname, dtype in (await conn.execute(q)).all():
                tables.setdefault(str(tname).lower(), {})[str(cname).lower()] = str(dtype)
        version = hashlib.sha256(json.dumps(tables, sort_keys=True).encode()).hexdigest()[:12]
        return SchemaSnapshot(tables, version)

    async def explain(self, sql: str) -> list[str]:
        """Optional dry run: `EXPLAIN` only (never ANALYZE), read-only transaction, statement timeout set on the engine."""
        if not self.explain_enabled:
            return []
        async with self.engine.connect() as conn:
            rows = (await conn.exec_driver_sql(f"EXPLAIN {sql}")).all()
        return [str(r[0]) for r in rows]


def build_context(question: str, snap: SchemaSnapshot, role: RolePolicy, max_tables: int = 8) -> tuple[str, list[str], list[str]]:
    """Minimal, role-filtered schema text for the LLM (names + types only, never row data), name-hint warnings,
    and the list of real tables the question names but the role may not access."""
    words = {_stem(w) for w in re.findall(r"[a-z_]+", question.lower())}
    denied = sorted(t for t in snap.tables if not role.table_allowed(t) and (_stem(t) in words or t in words))
    visible: dict[str, list[tuple[str, str]]] = {}
    for t, cols in snap.tables.items():
        if not role.table_allowed(t):
            continue
        visible[t] = [(c, ty) for c, ty in cols.items() if role.column_allowed(t, c)]

    def score(t: str) -> int:
        s = 5 * (_stem(t) in words or any(_stem(p) in words for p in t.split("_")))
        return s + sum(_stem(c) in words or any(_stem(p) in words for p in c.split("_")) for c, _ in visible[t])

    ranked = sorted(visible, key=score, reverse=True)
    chosen = [t for t in ranked if score(t) > 0][:max_tables] or ranked[:max_tables]
    lines = [f"- {t}({', '.join(f'{c} {ty}' for c, ty in visible[t])})" for t in chosen]

    warnings: list[str] = []
    hint_tables, hint_cols = extract_name_hints(question)
    for t in hint_tables:
        if t not in visible:
            warnings.append(f"Table '{t}' was not found or is not available for your role.")
    known_cols = {c for cols in visible.values() for c, _ in cols}
    for c in hint_cols:
        if c not in known_cols:
            warnings.append(f"Column '{c}' was not found or is not available for your role.")
    return "\n".join(lines), warnings, denied
