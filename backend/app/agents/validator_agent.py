"""Validator Agent: deterministic validation (no LLM). Database mode rewrites SQL with LIMIT/row filters."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState
from app.observability import VALIDATION_FAILURES


async def validator_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    kind = "python" if state["intent"] == "PYTHON_CODE" else "sql"
    general = state.get("query_mode") == "general"
    rep = await d.tools["validate"].ainvoke(
        {
            "code": state.get("generated_output") or "",
            "kind": kind,
            "role": state["role"],
            "schema_map": state.get("schema_map", {}),
            "query_mode": "general" if general else "database",
            "dialect": state.get("dialect", "postgresql"),
        }
    )
    out: dict[str, Any] = {"validation_report": rep}
    if rep["valid"]:
        if kind == "sql" and rep.get("sanitized"):
            out["generated_output"] = rep["sanitized"]
        out["warnings"] = sorted(set(state.get("warnings", [])) | set(rep["warnings"]))
        if kind == "sql" and not general and d.settings.dry_run_enabled:
            try:
                plan = await d.tools["explain"].ainvoke({"sql": out["generated_output"]})
                if plan:
                    out["warnings"] = out["warnings"] + [f"EXPLAIN dry-run OK ({plan[0][:80]})."]
            except Exception:  # noqa: BLE001
                out["warnings"] = out["warnings"] + ["EXPLAIN dry-run failed; the query may be invalid at runtime."]
    else:
        VALIDATION_FAILURES.labels(state["intent"]).inc()
    return out
