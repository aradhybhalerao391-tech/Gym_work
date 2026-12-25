"""Structured JSON logging, correlation IDs, secret redaction, and rolling latency metrics."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import threading
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any

# Correlation ID propagated across request handling and log records.
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("rg_request_id", default="-")

_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|secret|token|otp|totp|authorization|cookie|api[_-]?key|signature|credential)",
    re.IGNORECASE,
)
_REDACT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(rg_(?:member|owner)_session=)[^;\s]+", re.IGNORECASE), r"\1[REDACTED]"),
]


def redact_text(value: str) -> str:
    out = value
    for pat, repl in _REDACT_PATTERNS:
        out = pat.sub(repl, out)
    return out


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if _SENSITIVE_KEY_RE.search(k):
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = redact_mapping(v)
        elif isinstance(v, str):
            out[k] = redact_text(v)
        else:
            out[k] = v
    return out


class JsonLogFormatter(logging.Formatter):
    """Compact single-line JSON formatter with correlation ID and secret redaction."""

    _EXTRA_FIELDS = ("method", "path", "status", "duration_ms", "error_category", "event", "client_ip")

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None) or request_id_var.get("-"),
            "msg": redact_text(record.getMessage()),
        }
        for field in self._EXTRA_FIELDS:
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = val
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(redact_mapping(payload), default=str, separators=(",", ":"))


def configure_logging(level: str = "INFO", *, json_logs: bool = False) -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, (level or "INFO").upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler()
        root.addHandler(handler)
    formatter: logging.Formatter = (
        JsonLogFormatter() if json_logs else logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    for handler in root.handlers:
        handler.setFormatter(formatter)
    logging.getLogger("royal_gym").setLevel(getattr(logging, (level or "INFO").upper(), logging.INFO))


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 2)


class LatencyTracker:
    """Thread-safe bounded rolling latency tracker for API endpoints."""

    def __init__(self, max_samples_per_route: int = 500) -> None:
        self._lock = threading.Lock()
        self._max = max_samples_per_route
        self._samples: dict[str, deque[float]] = {}
        self._counts: dict[str, int] = {}
        self._errors: dict[str, int] = {}
        self._started_at = time.time()

    def record(self, route: str, duration_ms: float, status_code: int) -> None:
        with self._lock:
            buf = self._samples.get(route)
            if buf is None:
                buf = deque(maxlen=self._max)
                self._samples[route] = buf
            buf.append(float(duration_ms))
            self._counts[route] = self._counts.get(route, 0) + 1
            if status_code >= 500:
                self._errors[route] = self._errors.get(route, 0) + 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            routes: dict[str, dict[str, Any]] = {}
            all_samples: list[float] = []
            total_requests = 0
            total_errors = 0
            for route, buf in self._samples.items():
                vals = sorted(buf)
                all_samples.extend(vals)
                cnt = self._counts.get(route, 0)
                errs = self._errors.get(route, 0)
                total_requests += cnt
                total_errors += errs
                routes[route] = {
                    "count": cnt,
                    "errors": errs,
                    "error_rate": round(errs / cnt, 4) if cnt else 0.0,
                    "avg_ms": round(sum(vals) / len(vals), 2) if vals else 0.0,
                    "p50_ms": _percentile(vals, 50),
                    "p95_ms": _percentile(vals, 95),
                    "p99_ms": _percentile(vals, 99),
                }
            all_sorted = sorted(all_samples)
            return {
                "uptime_seconds": round(time.time() - self._started_at, 1),
                "total_requests": total_requests,
                "total_errors": total_errors,
                "error_rate": round(total_errors / total_requests, 4) if total_requests else 0.0,
                "overall": {
                    "avg_ms": round(sum(all_sorted) / len(all_sorted), 2) if all_sorted else 0.0,
                    "p50_ms": _percentile(all_sorted, 50),
                    "p95_ms": _percentile(all_sorted, 95),
                    "p99_ms": _percentile(all_sorted, 99),
                },
                "routes": routes,
            }

    def reset(self) -> None:
        with self._lock:
            self._samples.clear()
            self._counts.clear()
            self._errors.clear()
            self._started_at = time.time()


latency_tracker = LatencyTracker()
