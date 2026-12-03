"""Self-Correction Agent: turns validator errors into feedback for the generator (bounded by max retries)."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState


async def self_correction_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    errors = (state.get("validation_report") or {}).get("errors", [])
    return {
        "feedback": errors,
        "previous_output": state.get("generated_output"),
        "retry_count": state.get("retry_count", 0) + 1,
        "generated_output": None,
        "validation_report": None,
    }
