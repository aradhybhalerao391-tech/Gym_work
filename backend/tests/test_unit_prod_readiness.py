"""Unit tests for production-readiness primitives: config safety, cache, breakers, logging, metrics."""

from __future__ import annotations

import json
import logging
import time
from unittest.mock import MagicMock, patch

import pytest
import redis
from app import cache
from app.config import Settings
from app.observability import JsonLogFormatter, LatencyTracker, redact_mapping, redact_text
from app.resilience import CircuitBreaker, CircuitOpenError
from app.security import hash_password, password_needs_rehash, verify_password


def _valid_prod_settings(**overrides) -> Settings:
    base = {
        "app_env": "production",
        "session_secret": "s" * 40,
        "otp_pepper": "p" * 40,
        "owner_totp_encryption_key": "t" * 44,
        "device_token_encryption_key": "d" * 44,
        "cookie_secure": True,
        "sms_provider": "msg91",
        "razorpay_env": "live",
    }
    base.update(overrides)
    return Settings(**base)


def test_production_safety_accepts_strong_config() -> None:
    _valid_prod_settings().check_production_safety()


def test_production_safety_rejects_dev_defaults_and_duplicates() -> None:
    with pytest.raises(RuntimeError, match="session_secret"):
        _valid_prod_settings(session_secret="royal-gym-local-dev-session-secret-0123456789abcdef").check_production_safety()
    with pytest.raises(RuntimeError, match="distinct"):
        _valid_prod_settings(otp_pepper="s" * 40).check_production_safety()
    with pytest.raises(RuntimeError, match="whatsapp_app_secret"):
        _valid_prod_settings(whatsapp_access_token="tok", whatsapp_app_secret="").check_production_safety()
    with pytest.raises(RuntimeError, match="sms_provider"):
        _valid_prod_settings(sms_provider="dev").check_production_safety()


def test_password_hash_and_rehash_check() -> None:
    hashed = hash_password("StrongPass!2026")
    assert verify_password(hashed, "StrongPass!2026")
    assert not verify_password(hashed, "WrongPass!2026")
    assert password_needs_rehash(hashed) is False
    assert password_needs_rehash(None) is False
    assert password_needs_rehash("not-a-hash") is False


def test_circuit_breaker_transitions() -> None:
    cb = CircuitBreaker("test", failure_threshold=2, recovery_timeout_seconds=1.0)
    assert cb.status()["state"] == "CLOSED"

    cb.before_call()
    cb.record_failure("timeout")
    assert cb.status()["state"] == "CLOSED"

    cb.record_failure("http_503")
    assert cb.status()["state"] == "OPEN"
    with pytest.raises(CircuitOpenError):
        cb.before_call()

    # Simulate timeout elapsed to enter HALF_OPEN
    cb._opened_at = time.monotonic() - 2.0
    cb.before_call()
    assert cb.status()["state"] == "HALF_OPEN"

    cb.record_failure("still_down")
    assert cb.status()["state"] == "OPEN"

    cb._opened_at = time.monotonic() - 2.0
    cb.before_call()
    cb.record_success()
    assert cb.status()["state"] == "CLOSED"
    assert cb.status()["consecutive_failures"] == 0


def test_json_log_formatter_redacts_secrets() -> None:
    assert "[REDACTED]" in redact_text("Authorization: Bearer abc.def.ghi")
    assert "[REDACTED]" in redact_text("Cookie: rg_member_session=secretvalue; path=/")
    redacted = redact_mapping({"password": "p1", "otp_code": "123456", "nested": {"api_key": "k"}, "ok": "yes"})
    assert redacted == {"password": "[REDACTED]", "otp_code": "[REDACTED]", "nested": {"api_key": "[REDACTED]"}, "ok": "yes"}

    formatter = JsonLogFormatter()
    rec = logging.LogRecord("royal_gym.test", logging.INFO, __file__, 1, "Bearer supersecrettoken123", (), None)
    rec.request_id = "req-abc"
    rec.status = 200
    rec.duration_ms = 12.5
    parsed = json.loads(formatter.format(rec))
    assert parsed["request_id"] == "req-abc"
    assert parsed["status"] == 200
    assert parsed["duration_ms"] == 12.5
    assert "supersecrettoken123" not in parsed["msg"]
    assert "[REDACTED]" in parsed["msg"]


def test_latency_tracker_percentiles_and_errors() -> None:
    tracker = LatencyTracker(max_samples_per_route=100)
    for ms in (10, 20, 30, 40, 50, 60, 70, 80, 90, 100):
        tracker.record("GET /api/v1/public/plans", float(ms), 200)
    tracker.record("GET /api/v1/public/plans", 200.0, 503)

    snap = tracker.snapshot()
    assert snap["total_requests"] == 11
    assert snap["total_errors"] == 1
    route = snap["routes"]["GET /api/v1/public/plans"]
    assert route["p50_ms"] == 60.0
    assert route["p95_ms"] >= 100.0
    assert route["p99_ms"] >= route["p95_ms"]
    assert route["error_rate"] == pytest.approx(1 / 11, rel=1e-3)


def test_cache_fails_open_when_redis_is_unavailable() -> None:
    broken = MagicMock()
    broken.get.side_effect = redis.ConnectionError("down")
    broken.setex.side_effect = redis.ConnectionError("down")
    broken.delete.side_effect = redis.ConnectionError("down")
    with patch("app.cache.get_redis_client", return_value=broken):
        assert cache.cache_get("public:plans") is None
        assert cache.cache_set("public:plans", [{"id": 1}], 60) is False
        assert cache.cache_delete("public:plans") == 0
