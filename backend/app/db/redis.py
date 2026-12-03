"""Redis client factory."""

from __future__ import annotations

from redis.asyncio import Redis

from app.config import Settings


def make_redis(s: Settings) -> Redis:
    """Create an async Redis client (decode_responses=True; connection pool managed by redis-py)."""
    return Redis.from_url(s.redis_url, decode_responses=True, health_check_interval=30, socket_timeout=5)
