"""Supervisor (Super) Agent: owns the graph state, routes between sub-agents, enforces retry limits, decides stop/reject.

Pure, deterministic routing - no LLM is involved in control flow.
"""

from __future__ import annotations

from typing import Any

from app.agents.state import GraphState
from app.config import Settings

END = "end"


def decide_next(state: GraphState, s: Settings) -> str:
    """Return the name of the next worker (or END)."""
    if state.get("final_response") is not None:
        return END
    if state.get("steps", 0) >= s.max_graph_steps:
        return "abort"
    if state.get("input_mode") == "voice" and not state.get("transcript") and not state.get("blocked_reason"):
        return "voice"
    if not state.get("guard_done"):
        return "guard"
    if state.get("blocked_reason") or state.get("decision") == "error":
        return "respond"
    if state.get("intent") is None:
        return "route"
    if state.get("schema_context") is None:
        return "schema"
    if not state.get("cache_checked"):
        return "cache"
    if state.get("cache_hit"):
        return "respond"
    if state.get("generated_output") is None:
        return "generate"
    report = state.get("validation_report")
    if report is None:
        return "validate"
    if not report["valid"]:
        return "correct" if state.get("retry_count", 0) < s.max_retries else "respond"
    if not state.get("output_checked"):
        return "output_guard"
    return "respond"


def make_supervisor(s: Settings):  # type: ignore[no-untyped-def]
    async def supervisor(state: GraphState) -> dict[str, Any]:
        nxt = decide_next(state, s)
        update: dict[str, Any] = {"steps": state.get("steps", 0) + 1}
        if nxt == "abort":
            nxt = "respond"
            update.update(decision="error", errors=list(state.get("errors", [])) + ["step limit exceeded"])
        update["next"] = nxt
        return update

    return supervisor
