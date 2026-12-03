"""FastAPI application factory."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import api, ops
from app.config import get_settings
from app.container import build_container
from app.core.errors import install_error_handlers
from app.logging_conf import configure_logging
from app.observability import HTTP_LATENCY

DESCRIPTION = """
**QueryCopilot** turns a text or voice request into validated SQL or Python code.
SQL preview never executes statements. Python can run in a fresh, network-disabled container; database reads go through the user's role and row-filter policies.
Every validation decision is deterministic (sqlglot / AST), not LLM-based.
Authenticate via `POST /api/v1/auth/login` and send `Authorization: Bearer <token>`.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    s = get_settings()
    configure_logging(s.log_level, s.log_json)
    app.state.container = await build_container(s)
    structlog.get_logger().info("startup_complete", env=s.env, llm=s.llm_provider, policy=app.state.container.policy.version)
    try:
        yield
    finally:
        await app.state.container.aclose()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="QueryCopilot API",
        version="1.0.0",
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs" if s.env != "prod" else None,
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = str(uuid.uuid4())
        request.state.request_id = rid
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=rid)
        t0 = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        HTTP_LATENCY.labels(request.method, getattr(route, "path", "unmatched")).observe(time.perf_counter() - t0)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    install_error_handlers(app)
    app.include_router(api)
    app.include_router(ops)
    return app


app = create_app()
