"""Input Guardrail Agent: injection/jailbreak, length/format, language, PII masking (question and schema description)."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState
from app.guardrails.input_guardrails import check_input
from app.observability import GUARD_BLOCKS


async def input_guard_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    s = d.settings
    r = check_input(
        state.get("raw_input", ""),
        max_chars=s.max_input_chars,
        allowed_scripts=s.allowed_script_set,
        threshold=s.injection_threshold,
        classifier=d.injection_classifier,
    )
    if not r.allowed:
        GUARD_BLOCKS.labels(r.code or "unknown").inc()
        return {"guard_done": True, "blocked_reason": r.reason, "decision": "rejected_input", "text": ""}
    out: dict[str, Any] = {"guard_done": True, "text": r.sanitized, "pii_types": list(r.pii_types)}
    hint = (state.get("schema_hint") or "").strip()
    if hint:
        h = check_input(
            hint,
            max_chars=d.policy.general.max_schema_hint_chars,
            allowed_scripts=s.allowed_script_set,
            threshold=s.injection_threshold,
            classifier=None,
        )
        if not h.allowed:
            GUARD_BLOCKS.labels(f"schema_{h.code}").inc()
            return {
                "guard_done": True,
                "blocked_reason": f"Schema description: {h.reason}",
                "decision": "rejected_input",
                "text": r.sanitized,
            }
        out["schema_hint"] = h.sanitized
        out["pii_types"] = sorted(set(out["pii_types"]) | set(h.pii_types))
    else:
        out["schema_hint"] = ""
    return out
