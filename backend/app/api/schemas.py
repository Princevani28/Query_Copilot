"""Pydantic request/response models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.core.dialects import Dialect


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    role: str


class TextQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000, description="Natural-language request for SQL or Python code.")
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    mode: Literal["general", "database"] = Field(
        default="general",
        description="general = you describe the tables (any dialect, no DB needed); database = use the connected DB with RBAC.",
    )
    dialect: Dialect = "postgresql"
    output: Literal["auto", "sql", "python"] = "auto"
    schema_hint: str | None = Field(
        default=None, max_length=6000, description="Optional table/column description, e.g. employees(emp_id, name, salary)."
    )


class ClientErrorRequest(BaseModel):
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    input_mode: Literal["text", "voice"]
    status_code: int | None = Field(default=None, ge=400, le=599)
    request_id: str | None = Field(default=None, max_length=36)


class SqlPreviewRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20_000)
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    mode: Literal["general", "database"] = "general"
    dialect: Dialect = "postgresql"


class PythonExecutionRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20_000)
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    mode: Literal["general", "database"] = "general"
    dialect: Dialect = "postgresql"


class QueryResponse(BaseModel):
    type: Literal["sql", "python", "invalid"]
    content: str
    explanation: str
    warnings: list[str] = Field(default_factory=list)
    request_id: str
    transcript: str | None = Field(default=None, description="PII-masked transcript (voice requests only).")
    dialect: str | None = Field(default=None, description="SQL dialect used (general mode).")


class SqlPreviewResponse(BaseModel):
    valid: bool
    executed: Literal[False] = False
    preview: str | None = None
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    request_id: str


class PythonExecutionResponse(BaseModel):
    stdout: str = ""
    stderr: str = ""
    error: str | None = None
    timed_out: bool = False
    duration_ms: int = 0
    request_id: str


class HistoryItem(BaseModel):
    id: int
    session_id: str
    request_id: str
    question: str
    type: str
    content: str
    created_at: str


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody
