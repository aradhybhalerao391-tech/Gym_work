"""Session management, cookie helpers and FastAPI auth dependencies."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import Depends, Request, Response
from rg_db.models import Role, User
from rg_db.models import Session as AuthSession
from sqlalchemy import select
from sqlalchemy.orm import Session

from .common import get_setting
from .config import Settings, get_settings
from .db import get_db
from .errors import AppError, forbidden, unauthorized
from .security import new_csrf_token, new_token, sha256_hex
from .timeutil import ensure_utc, utcnow

MEMBER_COOKIE = "rg_member_session"
MEMBER_CSRF_COOKIE = "rg_member_csrf"
OWNER_COOKIE = "rg_owner_session"
OWNER_CSRF_COOKIE = "rg_owner_csrf"

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class AuthContext:
    user: User
    session: AuthSession
    audience: str  # MEMBER | OWNER


def client_ip(request: Request) -> str:
    settings = get_settings()
    trusted = max(int(getattr(settings, "trusted_proxy_count", 0) or 0), 0)
    if trusted > 0:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            parts = [p.strip() for p in forwarded.split(",") if p.strip()]
            if parts:
                idx = max(len(parts) - trusted, 0)
                return parts[idx][:64]
    return (request.client.host if request.client else "unknown")[:64]


def request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


def create_session(db: Session, user: User, audience: str, request: Request) -> tuple[AuthSession, str, str]:
    now = utcnow()
    if audience == "MEMBER":
        idle = timedelta(days=int(get_setting(db, "member_idle_days", 30)))
        absolute = timedelta(days=int(get_setting(db, "member_absolute_days", 90)))
    else:
        idle = timedelta(minutes=int(get_setting(db, "owner_idle_minutes", 120)))
        absolute = timedelta(hours=int(get_setting(db, "owner_absolute_hours", 8)))
    raw_token = new_token(32)
    csrf = new_csrf_token()
    row = AuthSession(
        user_id=user.id,
        audience=audience,
        token_hash=sha256_hex(raw_token),
        csrf_hash=sha256_hex(csrf),
        ip=client_ip(request),
        user_agent=(request.headers.get("user-agent") or "")[:300],
        created_at=now,
        last_seen_at=now,
        expires_at=now + idle,
        absolute_expires_at=now + absolute,
    )
    db.add(row)
    db.flush()
    return row, raw_token, csrf


def set_session_cookies(response: Response, audience: str, raw_token: str, csrf: str, settings: Settings) -> None:
    session_cookie = MEMBER_COOKIE if audience == "MEMBER" else OWNER_COOKIE
    csrf_cookie = MEMBER_CSRF_COOKIE if audience == "MEMBER" else OWNER_CSRF_COOKIE
    common = {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": "lax",
        "path": "/",
    }
    if settings.cookie_domain:
        common["domain"] = settings.cookie_domain
    response.set_cookie(session_cookie, raw_token, max_age=60 * 60 * 24 * 90, **common)
    response.set_cookie(
        csrf_cookie,
        csrf,
        max_age=60 * 60 * 24 * 90,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        domain=settings.cookie_domain or None,
    )


def clear_session_cookies(response: Response, audience: str, settings: Settings) -> None:
    session_cookie = MEMBER_COOKIE if audience == "MEMBER" else OWNER_COOKIE
    csrf_cookie = MEMBER_CSRF_COOKIE if audience == "MEMBER" else OWNER_CSRF_COOKIE
    kwargs: dict[str, object] = {
        "path": "/",
        "secure": settings.cookie_secure,
        "samesite": "lax",
    }
    if settings.cookie_domain:
        kwargs["domain"] = settings.cookie_domain
    response.delete_cookie(session_cookie, httponly=True, **kwargs)
    response.delete_cookie(csrf_cookie, httponly=False, **kwargs)


def verify_origin(request: Request, settings: Settings) -> None:
    """Reject browser requests whose Origin is present and not allowlisted."""
    origin = request.headers.get("origin")
    if not origin:
        return
    parsed = urlparse(origin)
    normalized = f"{parsed.scheme}://{parsed.netloc}"
    if normalized not in settings.allowed_origins():
        raise AppError(403, "ORIGIN_NOT_ALLOWED", "Request origin is not allowed.")


def verify_csrf(request: Request, auth: AuthContext) -> None:
    if request.method.upper() in SAFE_METHODS:
        return
    settings = get_settings()
    verify_origin(request, settings)
    header = request.headers.get("x-csrf-token")
    if not header or not auth.session.csrf_hash or sha256_hex(header) != auth.session.csrf_hash:
        raise AppError(403, "CSRF_FAILED", "Security token missing or invalid. Refresh and try again.")


def _load_auth(request: Request, db: Session, audience: str) -> AuthContext | None:
    cookie_name = MEMBER_COOKIE if audience == "MEMBER" else OWNER_COOKIE
    raw = request.cookies.get(cookie_name)
    if not raw:
        return None
    token_hash = sha256_hex(raw)
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if session is None or session.audience != audience:
        return None
    now = utcnow()
    if session.revoked_at is not None:
        return None
    if ensure_utc(session.expires_at) <= now or ensure_utc(session.absolute_expires_at) <= now:
        session.revoked_at = now
        return None
    user = db.get(User, session.user_id)
    if user is None or user.status != "ACTIVE":
        return None
    if audience == "MEMBER" and user.role != Role.MEMBER.value:
        return None
    if audience == "OWNER" and user.role not in (Role.OWNER.value, Role.SUPER_ADMIN.value):
        return None
    # Sliding idle expiry, bounded by absolute expiry.
    if audience == "MEMBER":
        idle = timedelta(days=int(get_setting(db, "member_idle_days", 30)))
    else:
        idle = timedelta(minutes=int(get_setting(db, "owner_idle_minutes", 120)))
    new_expiry = min(now + idle, ensure_utc(session.absolute_expires_at))
    if new_expiry > ensure_utc(session.expires_at):
        session.expires_at = new_expiry
    session.last_seen_at = now
    return AuthContext(user=user, session=session, audience=audience)


def _require_member_ctx(request: Request, db: Session, *, allow_password_change_required: bool) -> AuthContext:
    ctx = _load_auth(request, db, "MEMBER")
    if ctx is None:
        if _load_auth(request, db, "OWNER") is not None:
            raise forbidden("This session cannot access member routes.", "FORBIDDEN")
        raise unauthorized("Please sign in to continue.")
    verify_csrf(request, ctx)
    if ctx.user.must_change_password and not allow_password_change_required:
        raise AppError(403, "PASSWORD_CHANGE_REQUIRED", "Set a new password before continuing.")
    return ctx


def require_member(request: Request, db: Session = Depends(get_db, scope="function")) -> AuthContext:
    return _require_member_ctx(request, db, allow_password_change_required=False)


def require_member_session(request: Request, db: Session = Depends(get_db, scope="function")) -> AuthContext:
    """Member session that remains usable while a mandatory password change is pending.

    Only session inspection, logout, and change-password may use this dependency.
    """
    return _require_member_ctx(request, db, allow_password_change_required=True)


def require_owner(request: Request, db: Session = Depends(get_db, scope="function")) -> AuthContext:
    ctx = _load_auth(request, db, "OWNER")
    if ctx is None:
        if _load_auth(request, db, "MEMBER") is not None:
            raise forbidden("This session cannot access owner routes.", "FORBIDDEN")
        raise unauthorized("Owner sign-in required.")
    verify_csrf(request, ctx)
    return ctx


def require_super_admin(ctx: AuthContext = Depends(require_owner)) -> AuthContext:
    if ctx.user.role != Role.SUPER_ADMIN.value:
        raise forbidden("Only a super admin can perform this action.", "SUPER_ADMIN_REQUIRED")
    return ctx


def require_recent_reauth(ctx: AuthContext, db: Session) -> None:
    minutes = int(get_setting(db, "reauth_window_minutes", 10))
    last = ctx.user.reauthenticated_at
    if last is None or ensure_utc(last) + timedelta(minutes=minutes) < utcnow():
        raise AppError(403, "REAUTH_REQUIRED", "Confirm your password and authenticator code to continue.")


def revoke_session(session: AuthSession) -> None:
    session.revoked_at = utcnow()


def revoke_all_sessions(db: Session, user_id: uuid.UUID, *, audience: str | None = None, except_id: uuid.UUID | None = None) -> int:
    stmt = select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if audience:
        stmt = stmt.where(AuthSession.audience == audience)
    count = 0
    for s in db.scalars(stmt).all():
        if except_id and s.id == except_id:
            continue
        s.revoked_at = utcnow()
        count += 1
    return count


def totp_last_step_key(user_id: uuid.UUID) -> str:
    return f"rg:totp:last:{user_id}"


def new_session_id() -> str:
    return uuid.uuid4().hex


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
