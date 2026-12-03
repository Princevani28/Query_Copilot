"""Prometheus metrics shared across the app."""

from prometheus_client import Counter, Histogram

REQUESTS = Counter("qc_requests_total", "Query requests", ["endpoint", "decision", "intent"])
GUARD_BLOCKS = Counter("qc_guard_blocks_total", "Requests blocked by guardrails", ["code"])
VALIDATION_FAILURES = Counter("qc_validation_failures_total", "Validator rejections", ["intent"])
CACHE_RESULTS = Counter("qc_cache_total", "Answer cache lookups", ["result"])
LLM_LATENCY = Histogram("qc_llm_latency_seconds", "LLM call latency")
LLM_ERRORS = Counter("qc_llm_errors_total", "LLM call failures", ["kind"])
HTTP_LATENCY = Histogram("qc_http_latency_seconds", "HTTP latency", ["method", "path"])
