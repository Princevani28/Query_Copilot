"""Diagnostic: verify the configured LLM works.   docker compose exec backend python -m app.check_llm"""

from __future__ import annotations

import asyncio

from app.config import get_settings
from app.services.llm import MockLLM, build_llm


async def main() -> int:
    s = get_settings()
    key = s.groq_api_key.get_secret_value() if s.groq_api_key else ""
    print(
        f"provider={s.llm_provider} model={s.groq_model if s.llm_provider == 'groq' else s.hf_model} key={'set (' + key[:4] + '..., len ' + str(len(key)) + ')' if key else 'MISSING'}"
    )
    llm = build_llm(s)
    if isinstance(llm.inner, MockLLM):
        print(
            "RESULT: mock model is active -> answers are placeholders. Fix LLM_PROVIDER / GROQ_API_KEY in .env, then recreate the backend."
        )
        return 1
    try:
        out = await llm.generate("Reply with only SQL.", "<question>Write SELECT 1</question>")
    except Exception as e:  # noqa: BLE001
        print(f"RESULT: FAILED -> {e}")
        return 1
    print(f"RESULT: OK -> model replied: {out.strip()[:80]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
