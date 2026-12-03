"""LangGraph assembly: hub-and-spoke - every worker returns to the supervisor, which decides what happens next."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agents.cache_agent import cache_agent
from app.agents.deps import AgentDeps
from app.agents.generators import generator_agent
from app.agents.input_guard_agent import input_guard_agent
from app.agents.intent_agent import intent_agent
from app.agents.output_guard_agent import output_guard_agent
from app.agents.response_agent import response_agent
from app.agents.schema_agent import schema_agent
from app.agents.self_correction_agent import self_correction_agent
from app.agents.state import GraphState
from app.agents.supervisor import END as SUP_END
from app.agents.supervisor import make_supervisor
from app.agents.tools import build_tools
from app.agents.validator_agent import validator_agent
from app.agents.voice_agent import voice_agent

Node = Callable[[GraphState, AgentDeps], Awaitable[dict[str, Any]]]

WORKERS: dict[str, Node] = {
    "voice": voice_agent,
    "guard": input_guard_agent,
    "route": intent_agent,
    "schema": schema_agent,
    "cache": cache_agent,
    "generate": generator_agent,
    "validate": validator_agent,
    "correct": self_correction_agent,
    "output_guard": output_guard_agent,
    "respond": response_agent,
}


def build_graph(deps: AgentDeps, checkpointer: BaseCheckpointSaver | None = None):  # type: ignore[no-untyped-def]
    """Compile the supervisor graph."""
    deps.tools = build_tools(deps)
    g = StateGraph(GraphState)
    g.add_node("supervisor", make_supervisor(deps.settings))
    for name, fn in WORKERS.items():
        g.add_node(name, partial(fn, d=deps))  # type: ignore[call-arg]
        g.add_edge(name, "supervisor")
    g.add_edge(START, "supervisor")
    routes: dict[Any, Any] = {name: name for name in WORKERS}
    routes[SUP_END] = END
    g.add_conditional_edges("supervisor", lambda s: s["next"], routes)
    return g.compile(checkpointer=checkpointer)


def initial_state(
    *,
    request_id: str,
    user_id: str,
    role: str,
    session_id: str,
    raw_input: str,
    mode: str,
    audio_path: str | None,
    history_summary: str,
    query_mode: str = "database",
    dialect: str = "postgresql",
    output_pref: str = "auto",
    schema_hint: str = "",
) -> GraphState:
    """Fresh state for every request - resets all control flags so checkpointed threads never leak stale decisions."""
    return GraphState(
        request_id=request_id,
        user_id=user_id,
        role=role,
        session_id=session_id,
        raw_input=raw_input,
        input_mode="voice" if mode == "voice" else "text",
        audio_path=audio_path,
        transcript=None,
        text="",
        query_mode=query_mode,
        dialect=dialect,
        output_pref=output_pref,
        schema_hint=schema_hint,
        history_summary=history_summary,
        guard_done=False,
        blocked_reason=None,
        pii_types=[],
        intent=None,
        intent_confidence=0.0,
        schema_context=None,
        schema_version=None,
        schema_map={},
        cache_checked=False,
        cache_hit=False,
        generated_output=None,
        previous_output=None,
        feedback=[],
        validation_report=None,
        retry_count=0,
        output_checked=False,
        errors=[],
        warnings=[],
        final_response=None,
        decision=None,
        next="",
        steps=0,
    )
