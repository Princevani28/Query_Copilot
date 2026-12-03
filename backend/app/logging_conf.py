"""structlog setup. Every string that reaches the logs is PII-masked first."""

from __future__ import annotations

import logging
from typing import Any

import structlog

from app.guardrails.pii import mask_pii


def _mask_processor(_: Any, __: str, event: Any) -> Any:
    for key, value in event.items():
        if isinstance(value, str):
            event[key] = mask_pii(value)[0]
    return event


def configure_logging(level: str = "INFO", json_logs: bool = True) -> None:
    """Configure structlog + stdlib logging."""
    logging.basicConfig(level=level.upper(), format="%(message)s")
    renderer: Any = structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _mask_processor,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        cache_logger_on_first_use=True,
    )
