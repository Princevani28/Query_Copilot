"""All HTTP routes (versioned under /api/v1) plus health/readiness/metrics."""

from __future__ import annotations

import os
import tempfile
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, Response, UploadFile
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import select, text

from app.api.schemas import (
    ClientErrorRequest,
    ErrorResponse,
    HistoryItem,
    LoginRequest,
    PythonExecutionRequest,
    PythonExecutionResponse,
    QueryResponse,
    SqlPreviewRequest,
    SqlPreviewResponse,
    TextQueryRequest,
    TokenResponse,
)
from app.core.dialects import DIALECTS
from app.core.errors import ApiError
from app.core.rate_limit import client_ip, enforce_rate_limit
from app.core.security import CurrentUser, create_token, verify_password
from app.db.models import User
from app.services.query_service import run_query

api = APIRouter(prefix="/api/v1")
ops = APIRouter()
_ERR: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}


@api.post("/auth/login", response_model=TokenResponse, responses=_ERR, tags=["auth"])
async def login(body: LoginRequest, request: Request) -> TokenResponse:
    """Exchange username/password for a short-lived JWT. IP rate-limited to blunt brute force."""
    c = request.app.state.container
    await c.limiter.hit(f"login:{client_ip(request, c.settings.trust_proxy_headers)}", c.settings.rate_limit_login_per_min)
    async with c.app_sessions() as s:
        user = (await s.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if not verify_password(body.password, user.password_hash if user else None) or user is None:
        raise ApiError(401, "bad_credentials", "Invalid username or password.")
    cu = CurrentUser(user.id, user.username, user.role)
    tok = create_token(cu, c.settings.jwt_secret.get_secret_value(), c.settings.jwt_algorithm, c.settings.jwt_expire_minutes)
    return TokenResponse(access_token=tok, expires_in=c.settings.jwt_expire_minutes * 60, role=user.role)


@api.post("/query/text", response_model=QueryResponse, responses=_ERR, tags=["query"])
async def query_text(body: TextQueryRequest, request: Request, user: CurrentUser = Depends(enforce_rate_limit)) -> QueryResponse:
    """Convert a text request into SQL, Python code, or an 'invalid' response."""
    return await run_query(
        request.app.state.container,
        user,
        question=body.question,
        mode="text",
        session_id=body.session_id,
        request_id=request.state.request_id,
        query_mode=body.mode,
        dialect=body.dialect,
        output_pref=body.output,
        schema_hint=body.schema_hint or "",
    )


@api.post("/query/voice", response_model=QueryResponse, responses=_ERR, tags=["query"])
async def query_voice(
    request: Request,
    audio: UploadFile = File(...),
    session_id: str | None = Query(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    mode: str = Form("general", pattern="^(general|database)$"),
    dialect: str = Form("postgresql", pattern="^[a-z]{3,12}$"),
    output: str = Form("auto", pattern="^(auto|sql|python)$"),
    schema_hint: str = Form("", max_length=6000),
    user: CurrentUser = Depends(enforce_rate_limit),
) -> QueryResponse:
    """Upload audio (webm/wav/mp3/ogg/m4a). Transcribed with faster-whisper, then handled like a text request. Audio is deleted right after."""
    c = request.app.state.container
    ctype = (audio.content_type or "").split(";")[0]
    if not (ctype.startswith("audio/") or ctype in {"video/webm", "application/ogg"}):
        raise ApiError(415, "unsupported_media", "Upload an audio file.")
    limit = c.settings.max_audio_mb * 1024 * 1024
    fd, path = tempfile.mkstemp(suffix=".audio")
    try:
        size = 0
        with os.fdopen(fd, "wb") as f:
            while chunk := await audio.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise ApiError(413, "audio_too_large", f"Audio must be under {c.settings.max_audio_mb} MB.")
                f.write(chunk)
        return await run_query(
            c,
            user,
            question="",
            mode="voice",
            session_id=session_id,
            request_id=request.state.request_id,
            audio_path=path,
            query_mode=mode,
            dialect=dialect if dialect in DIALECTS else "postgresql",
            output_pref=output,
            schema_hint=schema_hint,
        )
    finally:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


@api.post("/execution/sql-preview", response_model=SqlPreviewResponse, responses=_ERR, tags=["execution"])
async def preview_sql(
    body: SqlPreviewRequest,
    request: Request,
    user: CurrentUser = Depends(enforce_rate_limit),
) -> dict[str, Any]:
    """Validate and normalize SQL for review without executing it."""
    return await request.app.state.container.execution.preview_sql(
        code=body.code,
        query_mode=body.mode,
        dialect=body.dialect,
        session_id=body.session_id,
        request_id=request.state.request_id,
        user=user,
    )


@api.post("/execution/python", response_model=PythonExecutionResponse, responses=_ERR, tags=["execution"])
async def execute_python(
    body: PythonExecutionRequest,
    request: Request,
    user: CurrentUser = Depends(enforce_rate_limit),
) -> dict[str, Any]:
    """Run Python in an isolated, network-disabled container."""
    return await request.app.state.container.execution.run_python(
        code=body.code,
        query_mode=body.mode,
        dialect=body.dialect,
        session_id=body.session_id,
        request_id=request.state.request_id,
        user=user,
    )


@api.get("/meta", tags=["ops"])
async def meta(request: Request) -> dict[str, Any]:
    """Public, non-sensitive runtime info for the UI: which LLM is active and which dialects are supported."""
    c = request.app.state.container
    return {
        "llm_provider": c.settings.llm_provider,
        "llm_model": c.llm.model_id,
        "mock_llm": c.settings.llm_provider == "mock",
        "demo_login": bool(c.settings.seed_demo_users and c.settings.env != "prod"),
        "dialects": [{"id": k, "label": v[1]} for k, v in DIALECTS.items()],
        "general_statements": c.policy.general.allowed_statements,
        "max_input_chars": c.settings.max_input_chars,
    }


@api.get("/history", response_model=list[HistoryItem], tags=["history"])
async def get_history(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    session_id: str | None = None,
    user: CurrentUser = Depends(enforce_rate_limit),
) -> list[dict]:  # type: ignore[type-arg]
    """Your PII-masked history, newest first."""
    return await request.app.state.container.history.list(user.id, limit, session_id)


@api.get("/history/sessions", tags=["history"])
async def get_history_sessions(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(enforce_rate_limit),
) -> list[dict[str, Any]]:
    """List chats grouped by session, including sessions whose transcript was deleted but logs remain."""
    return await request.app.state.container.history.list_sessions(user.id, limit)


@api.get("/history/{session_id}/logs", tags=["history"])
async def get_session_logs(
    request: Request,
    session_id: str = Path(..., pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    user: CurrentUser = Depends(enforce_rate_limit),
) -> list[dict[str, Any]]:
    """Return sanitized diagnostics for one of the caller's chat sessions."""
    return await request.app.state.container.history.logs(user.id, session_id)


@api.delete("/history/{session_id}", tags=["history"])
async def delete_session_history(
    request: Request,
    session_id: str = Path(..., pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    user: CurrentUser = Depends(enforce_rate_limit),
) -> dict[str, int]:
    """Delete a chat transcript but keep its diagnostic audit records."""
    return {"deleted": await request.app.state.container.history.delete_session(user.id, session_id)}


@api.post("/history/client-error", status_code=204, tags=["history"])
async def record_client_error(
    body: ClientErrorRequest,
    request: Request,
    user: CurrentUser = Depends(enforce_rate_limit),
) -> Response:
    """Record a sanitized browser-side request failure under the current session."""
    c = request.app.state.container
    status = f"HTTP {body.status_code}" if body.status_code is not None else "network failure"
    await c.audit.record(
        request_id=body.request_id or request.state.request_id,
        session_id=body.session_id,
        user_id=user.id,
        role=user.role,
        input_mode=body.input_mode,
        masked_question="",
        intent=None,
        decision="client_error",
        validator_ok="n/a",
        blocked_reason=f"Browser request failed: {status}.",
        pii_types=[],
        retries=0,
        cache_hit=False,
        model_id=c.llm.model_id,
        prompt_version=c.settings.prompt_version,
        policy_version=c.policy.version,
        latency_ms=0,
    )
    return Response(status_code=204)


@ops.get("/health", tags=["ops"])
async def health() -> dict[str, str]:
    """Liveness."""
    return {"status": "ok"}


@ops.get("/ready", tags=["ops"])
async def ready(request: Request, response: Response) -> dict[str, str]:
    """Readiness: Redis + app DB + target DB reachable."""
    c = request.app.state.container
    checks: dict[str, str] = {}
    try:
        await c.redis.ping()
        checks["redis"] = "ok"
    except Exception:  # noqa: BLE001
        checks["redis"] = "down"
    for name, eng in (("app_db", c.app_engine), ("target_db", c.target_engine)):
        try:
            async with eng.connect() as conn:
                await conn.execute(text("SELECT 1"))
            checks[name] = "ok"
        except Exception:  # noqa: BLE001
            checks[name] = "down"
    if "down" in checks.values():
        response.status_code = 503
    return checks


@ops.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    """Prometheus metrics (restrict at the network edge in production)."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
