"""Lightweight circuit breakers for external service providers."""

from __future__ import annotations

import threading
import time
from typing import Any


class CircuitOpenError(RuntimeError):
    """Raised when an external provider circuit is open."""

    def __init__(self, provider: str, retry_after_seconds: float) -> None:
        super().__init__(f"Circuit open for {provider}; retry in {retry_after_seconds:.0f}s")
        self.provider = provider
        self.retry_after_seconds = retry_after_seconds


class CircuitBreaker:
    """Thread-safe three-state circuit breaker (CLOSED -> OPEN -> HALF_OPEN)."""

    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
    ) -> None:
        self.name = name
        self.failure_threshold = max(int(failure_threshold), 1)
        self.recovery_timeout_seconds = max(float(recovery_timeout_seconds), 1.0)
        self._lock = threading.Lock()
        self._state = "CLOSED"
        self._failures = 0
        self._opened_at: float | None = None
        self._last_error: str | None = None

    def before_call(self) -> None:
        with self._lock:
            if self._state == "OPEN":
                elapsed = time.monotonic() - (self._opened_at or 0.0)
                if elapsed < self.recovery_timeout_seconds:
                    raise CircuitOpenError(self.name, self.recovery_timeout_seconds - elapsed)
                self._state = "HALF_OPEN"

    def record_success(self) -> None:
        with self._lock:
            self._state = "CLOSED"
            self._failures = 0
            self._opened_at = None
            self._last_error = None

    def record_failure(self, error: str | None = None) -> None:
        with self._lock:
            self._failures += 1
            if error:
                self._last_error = error[:200]
            if self._state == "HALF_OPEN" or self._failures >= self.failure_threshold:
                self._state = "OPEN"
                self._opened_at = time.monotonic()

    def status(self) -> dict[str, Any]:
        with self._lock:
            state = self._state
            remaining = 0.0
            if state == "OPEN" and self._opened_at is not None:
                remaining = max(self.recovery_timeout_seconds - (time.monotonic() - self._opened_at), 0.0)
            return {
                "name": self.name,
                "state": state,
                "consecutive_failures": self._failures,
                "failure_threshold": self.failure_threshold,
                "retry_after_seconds": round(remaining, 1),
                "last_error": self._last_error,
            }

    def reset(self) -> None:
        with self._lock:
            self._state = "CLOSED"
            self._failures = 0
            self._opened_at = None
            self._last_error = None


# Shared per-process provider breakers (stateless across requests, safe per worker).
razorpay_breaker = CircuitBreaker("razorpay", failure_threshold=5, recovery_timeout_seconds=30.0)
sms_breaker = CircuitBreaker("sms", failure_threshold=5, recovery_timeout_seconds=30.0)
fcm_breaker = CircuitBreaker("fcm", failure_threshold=5, recovery_timeout_seconds=60.0)
whatsapp_breaker = CircuitBreaker("whatsapp", failure_threshold=5, recovery_timeout_seconds=60.0)

ALL_BREAKERS = (razorpay_breaker, sms_breaker, fcm_breaker, whatsapp_breaker)


def breakers_snapshot() -> dict[str, dict[str, Any]]:
    return {b.name: b.status() for b in ALL_BREAKERS}
