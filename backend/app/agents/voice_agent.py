"""Voice Agent: speech-to-text with faster-whisper. Temp audio is deleted by the API layer."""

from __future__ import annotations

from typing import Any

from app.agents.deps import AgentDeps
from app.agents.state import GraphState
from app.services.voice import TranscriptionError


async def voice_agent(state: GraphState, d: AgentDeps) -> dict[str, Any]:
    if d.transcriber is None or not state.get("audio_path"):
        return {
            "blocked_reason": "Voice input is not available.",
            "guard_done": True,
            "decision": "rejected_input",
            "transcript": "",
        }
    try:
        text = await d.transcriber.transcribe(state["audio_path"] or "")
    except TranscriptionError as e:
        return {"blocked_reason": str(e), "guard_done": True, "decision": "rejected_input", "transcript": ""}
    return {"transcript": text, "raw_input": text}
