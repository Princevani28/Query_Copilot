"""JWT auth, password hashing and the current-user dependency."""

from __future__ import annotations

import time
from dataclasses import dataclass

import bcrypt
import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.errors import ApiError

_bearer = HTTPBearer(auto_error=False)
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt()).decode()


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated principal extracted from the JWT."""

    id: str
    username: str
    role: str


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    """Constant-ish time check (runs bcrypt even for unknown users to blunt user enumeration)."""
    try:
        ok = bcrypt.checkpw(password.encode(), (hashed or _DUMMY_HASH).encode())
    except ValueError:
        return False
    return ok and hashed is not None


def create_token(user: CurrentUser, secret: str, algorithm: str, expire_minutes: int) -> str:
    now = int(time.time())
    payload = {"sub": user.id, "usr": user.username, "role": user.role, "iat": now, "exp": now + expire_minutes * 60}
    return jwt.encode(payload, secret, algorithm=algorithm)


async def get_current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> CurrentUser:
    """FastAPI dependency: validates the Bearer JWT (signature, expiry) and returns the principal."""
    if creds is None:
        raise ApiError(401, "unauthenticated", "Missing bearer token.")
    s = request.app.state.container.settings
    try:
        claims = jwt.decode(
            creds.credentials,
            s.jwt_secret.get_secret_value(),
            algorithms=[s.jwt_algorithm],
            options={"require": ["exp", "sub", "role"]},
        )
    except jwt.PyJWTError as e:
        raise ApiError(401, "invalid_token", "Invalid or expired token.") from e
    return CurrentUser(id=str(claims["sub"]), username=str(claims.get("usr", "")), role=str(claims["role"]))
