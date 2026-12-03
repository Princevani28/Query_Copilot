"""Redis fixed-window rate limiter (per user and per IP)."""

from __future__ import annotations

import time

from fastapi import Depends, Request
from redis.asyncio import Redis

from app.core.errors import ApiError
from app.core.security import CurrentUser, get_current_user


class RateLimiter:
    """INCR + EXPIRE counters. Fails open if Redis is down (availability over strictness; logged by caller)."""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def hit(self, key: str, limit: int, window_s: int = 60) -> None:
        bucket = int(time.time() // window_s)
        full = f"rl:{key}:{bucket}"
        try:
            n = await self.redis.incr(full)
            if n == 1:
                await self.redis.expire(full, window_s + 1)
        except Exception:  # noqa: BLE001 - fail open
            return
        if n > limit:
            retry = window_s - int(time.time()) % window_s
            raise ApiError(429, "rate_limited", "Too many requests. Please slow down.", {"Retry-After": str(retry)})


def client_ip(request: Request, trust_proxy: bool) -> str:
    """Client IP; X-Forwarded-For is honoured only when TRUST_PROXY_HEADERS=true."""
    if trust_proxy and (xff := request.headers.get("x-forwarded-for")):
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(request: Request, user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Dependency: limit per user AND per IP, then return the user."""
    c = request.app.state.container
    await c.limiter.hit(f"user:{user.id}", c.settings.rate_limit_user_per_min)
    await c.limiter.hit(f"ip:{client_ip(request, c.settings.trust_proxy_headers)}", c.settings.rate_limit_ip_per_min)
    return user
