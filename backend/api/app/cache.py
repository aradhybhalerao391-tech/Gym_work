"""Fail-open Redis read-through cache for read-only, non-sensitive data.

Rules:
- PostgreSQL is always the authoritative source of truth.
- Never cache sensitive authentication, payment verification, or authorization state.
- If Redis is unreachable or disabled, reads fall through to PostgreSQL and writes
  are silently skipped without failing the request.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import redis

from .config import get_settings
from .ratelimit import get_redis_client

log = logging.getLogger("royal_gym.cache")

PREFIX = "rg:cache:"

# Canonical cache keys / prefixes
KEY_PUBLIC_PLANS = "public:plans"
KEY_PUBLIC_ANNOUNCEMENTS = "public:announcements"
KEY_PUBLIC_PRODUCTS = "public:products"
KEY_OWNER_DASHBOARD = "owner:dashboard:summary"


def product_key(slug: str) -> str:
    return f"public:product:{slug}"


def cache_get(key: str) -> Any | None:
    """Return cached JSON value or None on miss, disable, or Redis failure."""
    settings = get_settings()
    if not settings.cache_enabled:
        return None
    client = get_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(PREFIX + key)
        if raw is None:
            return None
        return json.loads(raw)
    except (redis.RedisError, ValueError, TypeError) as exc:
        log.debug("Cache read skipped for %s: %s", key, type(exc).__name__)
        return None


def cache_set(key: str, value: Any, ttl_seconds: int) -> bool:
    """Store JSON value in Redis with explicit TTL. Returns False if skipped/failed."""
    settings = get_settings()
    if not settings.cache_enabled or ttl_seconds <= 0:
        return False
    client = get_redis_client()
    if client is None:
        return False
    try:
        payload = json.dumps(value, default=str, separators=(",", ":"))
        client.setex(PREFIX + key, int(ttl_seconds), payload)
        return True
    except (redis.RedisError, ValueError, TypeError) as exc:
        log.debug("Cache write skipped for %s: %s", key, type(exc).__name__)
        return False


def cache_delete(*keys: str) -> int:
    """Delete one or more cache keys. Swallows Redis errors."""
    if not keys:
        return 0
    client = get_redis_client()
    if client is None:
        return 0
    try:
        return int(client.delete(*(PREFIX + k for k in keys)) or 0)
    except redis.RedisError as exc:
        log.debug("Cache delete skipped: %s", type(exc).__name__)
        return 0


def cache_delete_prefix(prefix: str) -> int:
    """Delete all keys matching `rg:cache:{prefix}*` via SCAN (non-blocking)."""
    client = get_redis_client()
    if client is None:
        return 0
    pattern = PREFIX + prefix + "*"
    deleted = 0
    try:
        batch: list[str] = []
        for k in client.scan_iter(match=pattern, count=100):
            batch.append(k)
            if len(batch) >= 100:
                deleted += int(client.delete(*batch) or 0)
                batch.clear()
        if batch:
            deleted += int(client.delete(*batch) or 0)
        return deleted
    except redis.RedisError as exc:
        log.debug("Cache prefix delete skipped for %s: %s", prefix, type(exc).__name__)
        return 0


def invalidate_plans() -> None:
    cache_delete(KEY_PUBLIC_PLANS, KEY_OWNER_DASHBOARD)


def invalidate_announcements() -> None:
    cache_delete(KEY_PUBLIC_ANNOUNCEMENTS)


def invalidate_products(slug: str | None = None) -> None:
    cache_delete(KEY_PUBLIC_PRODUCTS)
    if slug:
        cache_delete(product_key(slug))
    else:
        cache_delete_prefix("public:product:")


def invalidate_dashboard() -> None:
    cache_delete(KEY_OWNER_DASHBOARD)
