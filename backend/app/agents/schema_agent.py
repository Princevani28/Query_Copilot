"""Schema Agent. Database mode: role-filtered context from the connected DB. General mode: the user's own description."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState


async def schema_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    if state.get("query_mode") == "general":  # no database involved at all
        return {"schema_context": state.get("schema_hint", ""), "schema_version": "general", "schema_map": {}}
    res = await d.tools["schema"].ainvoke({"question": state.get("text", ""), "role": state["role"]})
    warnings = list(state.get("warnings", [])) + res["warnings"]
    if res["denied"]:
        names = ", ".join(res["denied"])
        return {
            "schema_context": "",
            "schema_version": res["version"],
            "schema_map": res["schema_map"],
            "warnings": warnings,
            "blocked_reason": f"Table(s) {names} are not available for your role.",
            "decision": "rejected_validation",
        }
    if not res["context"]:
        return {
            "schema_context": "",
            "schema_version": res["version"],
            "schema_map": res["schema_map"],
            "blocked_reason": "No tables are available to your role.",
            "decision": "invalid_intent",
            "warnings": warnings,
        }
    return {
        "schema_context": res["context"],
        "schema_version": res["version"],
        "schema_map": res["schema_map"],
        "warnings": warnings,
    }
