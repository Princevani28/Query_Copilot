"""Cache lookup step (Redis tool): reuse previously *validated* answers for the same role/schema/policy/dialect."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState
from app.observability import CACHE_RESULTS


def cache_text(state: GraphState) -> str:
    """Text that identifies a request for caching: question (+ dialect and schema description in general mode)."""
    if state.get("query_mode") == "general":
        return f"{state.get('dialect', '')}|{state.get('output_pref', '')}|{state.get('schema_hint', '')}|{state.get('text', '')}"
    return state.get("text", "")


async def cache_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    hit = await d.tools["cache"].ainvoke(
        {
            "question": cache_text(state),
            "intent": state["intent"],
            "role": state["role"],
            "schema_version": state["schema_version"],
        }
    )
    CACHE_RESULTS.labels("hit" if hit else "miss").inc()
    if not hit:
        return {"cache_checked": True, "cache_hit": False}
    return {
        "cache_checked": True,
        "cache_hit": True,
        "generated_output": hit["content"],
        "warnings": list(state.get("warnings", [])) + hit.get("warnings", []),
    }
