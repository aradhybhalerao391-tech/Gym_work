"""Redis-backed fixed-window rate limiter. Fails closed when Redis is down."""

from __future__ import annotations

import contextlib
from functools import lru_cache

import redis

from .config import get_settings
from .errors import AppError, service_unavailable, too_many


@lru_cache
def _client() -> redis.Redis:
    timeout = float(get_settings().redis_socket_timeout_seconds)
    return redis.Redis.from_url(
        get_settings().redis_url,
        socket_connect_timeout=timeout,
        socket_timeout=timeout,
        decode_responses=True,
        protocol=2,
    )


def get_redis_client() -> redis.Redis | None:
    """Return the shared Redis client, or None if initialization fails."""
    try:
        return _client()
    except Exception:
        return None


def reset_redis_cache() -> None:
    with contextlib.suppress(Exception):
        _client.cache_clear()


def rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """Raise 429 RATE_LIMITED when `key` exceeds `limit` hits per window.

    Fails closed (503 RATE_LIMITER_UNAVAILABLE) when Redis cannot be reached so
    authentication endpoints are never left unprotected.
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    redis_key = f"rg:rl:{key}"
    try:
        client = _client()
        pipe = client.pipeline()
        pipe.incr(redis_key)
        pipe.ttl(redis_key)
        count, ttl = pipe.execute()
        if ttl is None or ttl < 0:
            client.expire(redis_key, window_seconds)
            ttl = window_seconds
        if int(count) > limit:
            raise too_many("Too many attempts. Please wait and try again.", max(int(ttl), 1))
    except AppError:
        raise
    except redis.RedisError as exc:
        raise service_unavailable(
            "RATE_LIMITER_UNAVAILABLE",
            "This action is temporarily unavailable. Please try again shortly.",
        ) from exc


def redis_health() -> bool:
    try:
        return bool(_client().ping())
    except Exception:
        return False


def cooldown_acquire(key: str, seconds: int) -> bool:
    """Set a cooldown key if absent. Returns False if still cooling down."""
    try:
        return bool(_client().set(f"rg:cd:{key}", "1", nx=True, ex=seconds))
    except redis.RedisError as exc:
        raise service_unavailable("RATE_LIMITER_UNAVAILABLE", "This action is temporarily unavailable.") from exc


def get_int(key: str) -> int | None:
    try:
        value = _client().get(f"rg:{key}")
        return int(value) if value is not None else None
    except Exception:
        return None


def set_int(key: str, value: int, ex: int = 86400) -> None:
    with contextlib.suppress(Exception):
        _client().set(f"rg:{key}", str(value), ex=ex)


def cooldown_remaining(key: str) -> int:
    try:
        ttl = _client().ttl(f"rg:cd:{key}")
        return max(int(ttl), 0)
    except redis.RedisError:
        return 0
