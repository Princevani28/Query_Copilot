"""Provider-agnostic LLM interface + Hugging Face and mock implementations, with timeout + circuit breaker."""

from __future__ import annotations

import asyncio
import re
import time
from typing import Protocol

from app.config import Settings
from app.observability import LLM_ERRORS, LLM_LATENCY


class LLMUnavailable(Exception):
    """Raised when the LLM call failed, timed out, or the circuit is open."""


class LLMClient(Protocol):
    model_id: str

    async def generate(self, system: str, prompt: str) -> str: ...


class HFClient:
    """Hugging Face Inference (serverless / dedicated endpoint / local TGI-vLLM via HF_BASE_URL)."""

    def __init__(self, s: Settings) -> None:
        from huggingface_hub import AsyncInferenceClient

        token = s.hf_token.get_secret_value() if s.hf_token else None
        self.model_id = s.hf_model
        self._max_tokens, self._temp = s.llm_max_tokens, s.llm_temperature
        self._client = AsyncInferenceClient(model=s.hf_base_url or s.hf_model, token=token)

    async def generate(self, system: str, prompt: str) -> str:
        out = await self._client.chat_completion(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            max_tokens=self._max_tokens,
            temperature=max(self._temp, 0.01),
        )
        return str(out.choices[0].message.content or "")


class GroqClient:
    """Groq (OpenAI-compatible chat completions API) via httpx."""

    def __init__(self, s: Settings) -> None:
        import httpx

        key = s.groq_api_key.get_secret_value() if s.groq_api_key else ""
        if not key:
            raise ValueError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
        self.model_id = s.groq_model
        self._max_tokens, self._temp = s.llm_max_tokens, s.llm_temperature
        self._client = httpx.AsyncClient(
            base_url=s.groq_base_url, headers={"Authorization": f"Bearer {key}"}, timeout=s.llm_timeout_s
        )

    async def generate(self, system: str, prompt: str) -> str:
        r = await self._client.post(
            "/chat/completions",
            json={
                "model": self.model_id,
                "temperature": self._temp,
                "max_tokens": self._max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            },
        )
        if r.status_code >= 400:
            try:
                detail = str(r.json().get("error", {}).get("message", ""))[:160]
            except ValueError:
                detail = r.text[:160]
            raise RuntimeError(f"Groq HTTP {r.status_code}: {detail}")
        return str(r.json()["choices"][0]["message"]["content"] or "")


class MockLLM:
    """Offline deterministic stand-in so the stack runs without a model. NOT for production."""

    model_id = "mock-heuristic"
    _TABLE = re.compile(r"^- (\w+)\(([^)]*)\)", re.M)

    async def generate(self, system: str, prompt: str) -> str:
        m_q = re.search(r"<question>(.*?)</question>", prompt, re.S)
        question = (m_q.group(1) if m_q else "").lower()
        wants_python = re.search(r"\bpython\b", system, re.IGNORECASE) is not None
        tables = {m.group(1): [c.strip().split(" ")[0] for c in m.group(2).split(",")] for m in self._TABLE.finditer(prompt)}
        if not tables:  # general mode: tables are described by the user, e.g. employees(emp_id, name)
            block = re.search(r"<user_schema>(.*?)</user_schema>", prompt, re.S)
            src = block.group(1) if block else question
            tables = {
                m.group(1): [c.strip().split(" ")[0] for c in m.group(2).split(",")]
                for m in re.finditer(r"(\w+)\s*\(([^)]*)\)", src)
            }
        if not tables:
            return "SELECT 1"
        words = set(re.findall(r"[a-z_]+", question))
        stem = lambda w: w[:-1] if w.endswith("s") else w  # noqa: E731
        best = max(tables, key=lambda t: sum(stem(t) == stem(w) for w in words) * 10 + sum(c in words for c in tables[t]))
        cols = [c for c in tables[best] if c in words]
        retry = "<validator_errors>" in prompt
        if any(p in question for p in ("how many", "count", "number of")):
            sql = f"SELECT COUNT(*) AS total FROM {best}"
        else:
            if cols:
                select = ", ".join(cols)
            elif retry:
                select = ", ".join(tables[best][:4])  # corrected attempt: explicit allowed columns
            else:
                select = "*"
            sql = f"SELECT {select} FROM {best}"
            top = re.search(r"top (\d+)", question)
            if top and cols:
                sql += f" ORDER BY {cols[-1]} DESC LIMIT {top.group(1)}"
        if wants_python:
            return (
                "import pandas as pd\nfrom sqlalchemy import create_engine, text\n\n"
                "engine = create_engine(DATABASE_URL)  # set DATABASE_URL in your environment\n"
                f'df = pd.read_sql(text("{sql}"), engine)\nprint(df.head())\n'
            )
        return sql


class CircuitBreaker:
    """Opens after N consecutive failures; half-opens after `reset_s`."""

    def __init__(self, threshold: int, reset_s: float) -> None:
        self.threshold, self.reset_s = threshold, reset_s
        self.failures, self.opened_at = 0, 0.0

    def allow(self) -> bool:
        if self.failures < self.threshold:
            return True
        return time.monotonic() - self.opened_at >= self.reset_s  # half-open: let one probe through

    def success(self) -> None:
        self.failures = 0

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()


class GuardedLLM:
    """Wraps any LLMClient with timeout, circuit breaker and metrics."""

    def __init__(self, inner: LLMClient, timeout_s: float, breaker: CircuitBreaker) -> None:
        self.inner, self.timeout_s, self.breaker = inner, timeout_s, breaker

    @property
    def model_id(self) -> str:
        return self.inner.model_id

    async def generate(self, system: str, prompt: str) -> str:
        if not self.breaker.allow():
            LLM_ERRORS.labels("circuit_open").inc()
            raise LLMUnavailable("LLM temporarily unavailable (circuit open).")
        start = time.perf_counter()
        try:
            async with asyncio.timeout(self.timeout_s):
                out = await self.inner.generate(system, prompt)
        except TimeoutError as e:
            self.breaker.failure()
            LLM_ERRORS.labels("timeout").inc()
            raise LLMUnavailable("LLM timed out.") from e
        except Exception as e:  # noqa: BLE001
            self.breaker.failure()
            LLM_ERRORS.labels("error").inc()
            import structlog

            structlog.get_logger().error("llm_call_failed", error=repr(e)[:300])
            raise LLMUnavailable(f"LLM error: {str(e)[:200] or type(e).__name__}") from e
        self.breaker.success()
        LLM_LATENCY.observe(time.perf_counter() - start)
        return out


def build_llm(s: Settings) -> GuardedLLM:
    """Factory driven by LLM_PROVIDER."""
    inner: LLMClient
    if s.llm_provider == "mock":
        inner = MockLLM()
    elif s.llm_provider == "groq":
        if not s.groq_api_key and s.env != "prod":  # keep the app usable; the UI banner + logs explain what to fix
            import structlog

            structlog.get_logger().error("groq_key_missing", hint="Set GROQ_API_KEY in .env; falling back to the mock model")
            inner = MockLLM()
        else:
            inner = GroqClient(s)
    else:
        inner = HFClient(s)
    return GuardedLLM(inner, s.llm_timeout_s, CircuitBreaker(s.breaker_failure_threshold, s.breaker_reset_s))
