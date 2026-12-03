"""Consistent API error format: {"error": {"code", "message", "request_id"}}."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import structlog


class ApiError(Exception):
    """Raise anywhere in request handling to return a structured error."""

    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


def _body(request: Request, code: str, message: str) -> dict[str, dict[str, str]]:
    rid = getattr(request.state, "request_id", "-")
    return {"error": {"code": code, "message": message, "request_id": rid}}


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers so every failure uses the same envelope."""

    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(_body(request, exc.code, exc.message), status_code=exc.status, headers=exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(_body(request, "http_error", str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _val(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", [])[1:])
        return JSONResponse(_body(request, "validation_error", f"{loc}: {first.get('msg', 'invalid input')}"), status_code=422)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        structlog.get_logger().error("unhandled_exception", error=type(exc).__name__)
        return JSONResponse(_body(request, "internal_error", "Internal server error."), status_code=500)
