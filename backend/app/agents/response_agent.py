"""Response Agent: formats the final output, explanation and warnings; stores validated answers in the cache."""

from __future__ import annotations

from typing import Any

from app.agents.cache_agent import cache_text
from app.agents.deps import AgentDeps
from app.agents.state import GraphState
from app.core.dialects import label


def _explain(state: GraphState, tables: list[str], max_rows: int) -> str:
    where = ", ".join(tables) or "your tables"
    if state.get("query_mode") == "general":
        if state["intent"] == "PYTHON_CODE":
            return "Python code for your request. Run is available in an isolated sandbox."
        return f"{label(state.get('dialect', 'postgresql'))} SQL for the task you described. Not executed; run it in your own database."
    if state["intent"] == "PYTHON_CODE":
        return (
            f"Pandas/SQLAlchemy code reading from {where}. Run uses a sandbox and applies "
            "your database role, row filters, and query limits."
        )
    return (
        f"Read-only SELECT over {where}. It was checked against the schema and your "
        f"role's permissions, and is capped at {max_rows} rows. It has not been executed."
    )


async def response_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    rid, warnings = state["request_id"], list(state.get("warnings", []))
    dialect = state.get("dialect") if state.get("query_mode") == "general" else None
    if state.get("decision") == "error":
        return {
            "final_response": {
                "type": "invalid",
                "content": "",
                "explanation": "The generation service is temporarily unavailable.",
                "warnings": warnings,
                "request_id": rid,
            },
            "decision": "error",
        }
    if state.get("blocked_reason"):
        decision = state.get("decision") or "rejected_input"
        return {
            "final_response": {
                "type": "invalid",
                "content": f"Invalid question: {state['blocked_reason']}",
                "explanation": "No SQL or code was generated.",
                "warnings": warnings,
                "request_id": rid,
            },
            "decision": decision,
        }
    report = state.get("validation_report")
    if not state.get("cache_hit") and (report is None or not report["valid"]):
        msg = "; ".join((report or {}).get("errors", [])) or "validation failed"
        return {
            "final_response": {
                "type": "invalid",
                "content": f"Invalid question: I could not produce a safe query ({msg}).",
                "explanation": f"Rejected after {state.get('retry_count', 0)} correction attempt(s).",
                "warnings": warnings,
                "request_id": rid,
            },
            "decision": "rejected_validation",
        }

    content = state["generated_output"] or ""
    rtype = "python" if state["intent"] == "PYTHON_CODE" else "sql"
    tables = (report or {}).get("tables", []) if report else []
    if state.get("retry_count"):
        warnings.append(f"Auto-corrected after {state['retry_count']} validation attempt(s).")
    if getattr(d.llm, "model_id", "").startswith("mock"):
        warnings.append(
            "Mock model active: this is a placeholder answer. Set LLM_PROVIDER=groq (or hf) and a key for real results."
        )
    if state.get("cache_hit"):
        decision = "cache_hit"
    else:
        decision = "allowed"
        key = d.cache.key(
            cache_text(state), state["intent"] or "", state["role"], state["schema_version"] or "", d.policy.version
        )
        await d.cache.set(
            key, {"content": content, "warnings": [w for w in warnings if not w.startswith(("Auto-corrected", "Mock model"))]}
        )
    return {
        "final_response": {
            "type": rtype,
            "content": content,
            "explanation": _explain(state, tables, d.policy.limits.max_rows),
            "warnings": sorted(set(warnings)),
            "request_id": rid,
            "dialect": dialect,
        },
        "decision": decision,
    }
