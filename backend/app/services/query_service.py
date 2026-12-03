"""Orchestrates one request: memory -> graph -> audit -> history -> metrics."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from app.agents.graph import initial_state
from app.api.schemas import QueryResponse
from app.core.errors import ApiError
from app.core.security import CurrentUser
from app.observability import REQUESTS

if TYPE_CHECKING:
    from app.container import Container


async def run_query(
    c: "Container",
    user: CurrentUser,
    *,
    question: str,
    mode: str,
    session_id: str | None,
    request_id: str,
    audio_path: str | None = None,
    query_mode: str = "database",
    dialect: str = "postgresql",
    output_pref: str = "auto",
    schema_hint: str = "",
) -> QueryResponse:
    sid = session_id or "default"
    t0 = time.perf_counter()
    summary = await c.history.context(user.id, sid)
    state = initial_state(
        request_id=request_id,
        user_id=user.id,
        role=user.role,
        session_id=sid,
        raw_input=question,
        mode=mode,
        audio_path=audio_path,
        history_summary=summary,
        query_mode=query_mode,
        dialect=dialect,
        output_pref=output_pref,
        schema_hint=schema_hint,
    )
    result = await c.graph.ainvoke(state, config={"configurable": {"thread_id": f"{user.id}:{sid}"}, "recursion_limit": 120})
    final, decision = result["final_response"], result.get("decision") or "allowed"
    report = result.get("validation_report")
    latency_ms = int((time.perf_counter() - t0) * 1000)
    masked = result.get("text") or ""

    await c.audit.record(
        request_id=request_id,
        session_id=sid,
        user_id=user.id,
        role=user.role,
        input_mode=mode,
        masked_question=masked,
        intent=result.get("intent"),
        decision=decision,
        validator_ok=(report or {}).get("valid", "n/a"),
        blocked_reason=result.get("blocked_reason")
        or (str((result.get("errors") or [""])[0]) if decision == "error" and result.get("errors") else None),
        pii_types=result.get("pii_types", []),
        retries=result.get("retry_count", 0),
        cache_hit=result.get("cache_hit", False),
        model_id=c.llm.model_id,
        prompt_version=c.settings.prompt_version,
        policy_version=c.policy.version,
        latency_ms=latency_ms,
    )
    REQUESTS.labels(f"query_{mode}", decision, result.get("intent") or "none").inc()

    if decision == "error":
        detail = (result.get("errors") or [""])[0]
        msg = "The generation service is temporarily unavailable. Please retry shortly."
        if c.settings.env != "prod" and detail:  # surface the real cause while developing
            msg += f" Cause: {detail}"
        raise ApiError(503, "generation_unavailable", msg)
    await c.history.add_turn(user.id, sid, request_id, masked or "[blocked input]", final["type"], final["content"])
    return QueryResponse(**final, transcript=(result.get("transcript") and masked) or None)
