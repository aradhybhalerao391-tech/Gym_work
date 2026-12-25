"""Uniform API errors and envelope: {error:{code,message,details,request_id}}."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def bad_request(code: str, message: str, details: Any = None) -> AppError:
    return AppError(400, code, message, details)


def unauthorized(message: str = "Sign in to continue.", code: str = "UNAUTHENTICATED") -> AppError:
    return AppError(401, code, message)


def forbidden(message: str = "You do not have access to this resource.", code: str = "FORBIDDEN") -> AppError:
    return AppError(403, code, message)


def not_found(message: str = "Resource not found.", code: str = "NOT_FOUND") -> AppError:
    return AppError(404, code, message)


def conflict(code: str, message: str, details: Any = None) -> AppError:
    return AppError(409, code, message, details)


def unprocessable(code: str, message: str, details: Any = None) -> AppError:
    return AppError(422, code, message, details)


def too_many(message: str, retry_after: int) -> AppError:
    return AppError(429, "RATE_LIMITED", message, {"retry_after": retry_after}, {"Retry-After": str(retry_after)})


def service_unavailable(code: str, message: str, details: Any = None) -> AppError:
    return AppError(503, code, message, details)
