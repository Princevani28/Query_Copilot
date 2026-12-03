"""Output guardrail step: scan generated content for secrets, PII and policy violations."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState
from app.guardrails.output_guardrails import scan_output
from app.observability import GUARD_BLOCKS


async def output_guard_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    scan = scan_output(state.get("generated_output") or "")
    if scan.ok:
        return {"output_checked": True}
    GUARD_BLOCKS.labels("output").inc()
    return {
        "output_checked": True,
        "decision": "rejected_output",
        "generated_output": None,
        "blocked_reason": "The generated output was withheld by output safety checks (" + ", ".join(scan.findings) + ").",
    }
