"""FastAPI application factory for the ROYAL GYM API."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import get_settings
from .db import init_db
from .errors import AppError
from .observability import configure_logging, latency_tracker, request_id_var
from .routers import (
    attendance,
    auth,
    engagement,
    files,
    me_extra,
    member,
    merch,
    owner,
    progress,
    public,
    reports,
    webhooks,
    workouts,
)
from .scheduler import start_scheduler, stop_scheduler

log = logging.getLogger("royal_gym.api")

API_PREFIX = "/api/v1"


def _error_response(status_code: int, code: str, message: str, request_id: str, details: Any = None, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details, "request_id": request_id}},
        headers=headers,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.check_production_safety()
    configure_logging(settings.log_level, json_logs=settings.log_json or settings.is_production)
    init_db(settings.database())
    handle = start_scheduler()
    try:
        yield
    finally:
        await stop_scheduler(handle)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ROYAL GYM API",
        version=settings.release_version,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    app.add_middleware(GZipMiddleware, minimum_size=1000)

    origins = settings.allowed_origins()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-Id"],
        expose_headers=["X-Request-Id", "Retry-After"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        # Check emergency maintenance mode
        if (
            not request.url.path.startswith(f"{API_PREFIX}/health/")
            and not request.url.path.startswith(f"{API_PREFIX}/auth/")
            and not request.url.path.startswith(f"{API_PREFIX}/public/")
            and not request.url.path.startswith("/_next")
            and settings.emergency_maintenance_mode
        ):
            return _error_response(
                503,
                "MAINTENANCE_MODE",
                "The service is temporarily unavailable for maintenance. Please try again shortly.",
                str(uuid.uuid4()).hex[:64],
            )

        rid = (request.headers.get("x-request-id") or uuid.uuid4().hex)[:64]
        request.state.request_id = rid
        token = request_id_var.set(rid)
        t0 = time.perf_counter()
        error_category: str | None = None
        try:
            try:
                response = await call_next(request)
            except Exception as exc:
                error_category = type(exc).__name__
                log.exception("Unhandled error on %s %s (request %s)", request.method, request.url.path, rid)
                response = _error_response(500, "INTERNAL_ERROR", "Something went wrong on our side. Please try again.", rid)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            route_obj = request.scope.get("route")
            route_label = f"{request.method} {getattr(route_obj, 'path', request.url.path)}"
            latency_tracker.record(route_label, duration_ms, response.status_code)
            response.headers["X-Request-Id"] = rid
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            response.headers.setdefault("Cache-Control", "no-store")
            if settings.is_production:
                response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            if not settings.is_test:
                response.headers.setdefault(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none';",
                )
            if request.url.path != f"{API_PREFIX}/health/live":
                log.log(
                    logging.WARNING if response.status_code >= 500 else logging.INFO,
                    "%s %s %s %.2fms",
                    request.method,
                    request.url.path,
                    response.status_code,
                    duration_ms,
                    extra={
                        "event": "http_request",
                        "request_id": rid,
                        "method": request.method,
                        "path": request.url.path,
                        "status": response.status_code,
                        "duration_ms": duration_ms,
                        "error_category": error_category,
                    },
                )
            return response
        finally:
            request_id_var.reset(token)

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        rid = getattr(request.state, "request_id", "-")
        return _error_response(exc.status_code, exc.code, exc.message, rid, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        rid = getattr(request.state, "request_id", "-")
        details = [{"loc": [str(p) for p in e.get("loc", [])], "msg": e.get("msg", ""), "type": e.get("type", "")} for e in exc.errors()]
        return _error_response(422, "VALIDATION_ERROR", "Some of the submitted fields are invalid.", rid, details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        rid = getattr(request.state, "request_id", "-")
        code = {400: "BAD_REQUEST", 401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 409: "CONFLICT", 413: "PAYLOAD_TOO_LARGE", 415: "UNSUPPORTED_MEDIA_TYPE", 429: "RATE_LIMITED"}.get(exc.status_code, "HTTP_ERROR")
        message = str(exc.detail) if exc.detail and exc.status_code != 404 else ("Resource not found." if exc.status_code == 404 else "Request failed.")
        return _error_response(exc.status_code, code, message, rid, headers=dict(getattr(exc, "headers", None) or {}))

    for router in (
        public.router,
        auth.router,
        member.router,
        me_extra.router,
        attendance.router,
        reports.router,
        progress.router,
        merch.router,
        workouts.router,
        engagement.router,
        files.router,
        owner.router,
        webhooks.router,
    ):
        app.include_router(router, prefix=API_PREFIX)

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {"service": "ROYAL GYM API", "docs": "/docs", "health": f"{API_PREFIX}/health/live"}

    return app


app = create_app()
