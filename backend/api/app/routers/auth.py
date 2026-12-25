"""Member and owner authentication routes."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import MemberProfile, OtpChallenge, OwnerLoginChallenge, Role, User
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..common import write_audit
from ..config import Settings, get_settings
from ..db import get_db
from ..deps import (
    AuthContext,
    clear_session_cookies,
    client_ip,
    create_session,
    request_id,
    require_member_session,
    require_owner,
    require_recent_reauth,
    revoke_all_sessions,
    revoke_session,
    set_session_cookies,
    verify_origin,
)
from ..errors import AppError, conflict, too_many, unauthorized, unprocessable
from ..providers import send_sms_otp, sms_is_dev, sms_verify_code
from ..security import (
    decrypt_value,
    derive_dev_fernet_key,
    encrypt_value,
    hash_password,
    hash_secret,
    new_otp_code,
    new_token,
    new_totp_secret,
    normalize_phone,
    password_needs_rehash,
    sha256_hex,
    totp_provisioning_uri,
    validate_new_member_password,
    verify_password,
    verify_secret,
    verify_totp_step,
)
from ..serializers import dt, user_public
from ..timeutil import utcnow

router = APIRouter()

OTP_TTL_SECONDS = 300
OTP_RESEND_SECONDS = 60
OWNER_CHALLENGE_SECONDS = 300


class MemberLoginBody(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)


class OtpRequestBody(BaseModel):
    phone: str = Field(..., min_length=1, max_length=32)
    full_name: str | None = Field(default=None, max_length=120)


class OtpVerifyBody(BaseModel):
    phone: str = Field(..., min_length=1, max_length=32)
    code: str = Field(..., pattern=r"^\d{6}$")


class MemberChangePasswordBody(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=1, max_length=128)


class OwnerLoginBody(BaseModel):
    email: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)


class OwnerTotpBody(BaseModel):
    challenge_token: str = Field(..., min_length=1, max_length=128)
    code: str = Field(..., pattern=r"^\d{6}$")


class OwnerReauthBody(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)
    code: str = Field(..., pattern=r"^\d{6}$")


def _totp_key(settings: Settings) -> str:
    return settings.owner_totp_encryption_key or derive_dev_fernet_key(f"owner-totp:{settings.session_secret}")


def _member_phone_lookup(identifier: str) -> str | None:
    if not re.fullmatch(r"[\d\s()+.-]+", identifier):
        return None
    try:
        return normalize_phone(identifier)
    except ValueError:
        return None


def _auth_failure(
    db: Session,
    request: Request,
    action: str,
    *,
    user: User | None = None,
    entity_type: str = "user",
) -> None:
    write_audit(
        db,
        None,
        action,
        entity_type=entity_type,
        entity_id=user.id if user else None,
        request_id=request_id(request),
        ip=client_ip(request),
    )


def _last_totp_step(db: Session, user_id: uuid.UUID) -> int | None:
    value = db.scalar(select(func.max(OwnerLoginChallenge.last_totp_step)).where(OwnerLoginChallenge.user_id == user_id))
    return int(value) if value is not None else None


def _public_auth_user(db: Session, user: User) -> dict[str, Any]:
    result = user_public(user)
    if user.role == Role.MEMBER.value:
        profile = db.get(MemberProfile, user.id)
        if profile and profile.email:
            result["email"] = profile.email
    return result


@router.post("/auth/member/login")
def member_login(
    body: MemberLoginBody,
    request: Request,
    response: Response,
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    settings = get_settings()
    verify_origin(request, settings)
    ip = client_ip(request)
    ratelimit.rate_limit(f"memberlogin:ip:{ip}", 20, 900)

    identifier = body.identifier.strip().lower()
    ratelimit.rate_limit(f"memberlogin:identifier:{identifier}", 10, 900)
    conditions = [func.lower(User.email) == identifier, func.lower(User.username) == identifier]
    phone = _member_phone_lookup(identifier)
    if phone:
        conditions.append(User.phone == phone)
    user = db.scalar(
        select(User)
        .outerjoin(MemberProfile, MemberProfile.user_id == User.id)
        .where(
            or_(*conditions, func.lower(MemberProfile.email) == identifier),
            User.role == Role.MEMBER.value,
        )
    )

    if user is None or user.status != "ACTIVE" or not verify_password(user.password_hash, body.password):
        _auth_failure(db, request, "auth.member_login_failed", user=user)
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")

    now = utcnow()
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = now
    session, raw_token, csrf = create_session(db, user, "MEMBER", request)
    write_audit(db, user, "auth.member_login", entity_type="user", entity_id=user.id, request_id=request_id(request), ip=ip)
    set_session_cookies(response, "MEMBER", raw_token, csrf, settings)
    return {
        "user": _public_auth_user(db, user),
        "must_change_password": bool(user.must_change_password),
        "session_expires_at": dt(session.expires_at),
    }


@router.post("/auth/member/otp/request", status_code=202)
def member_otp_request(
    body: OtpRequestBody,
    request: Request,
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    settings = get_settings()
    verify_origin(request, settings)
    try:
        phone = normalize_phone(body.phone)
    except ValueError as exc:
        raise unprocessable("INVALID_PHONE", str(exc)) from exc

    ip = client_ip(request)
    ratelimit.rate_limit(f"otp:ip:{ip}", 20, 900)
    ratelimit.rate_limit(f"otp:phone:{phone}", 5, 86_400)
    if not ratelimit.cooldown_acquire(f"otp:{phone}", OTP_RESEND_SECONDS):
        retry_after = max(ratelimit.cooldown_remaining(f"otp:{phone}"), 1)
        raise too_many("Please wait before requesting another code.", retry_after)

    now = utcnow()
    previous = db.scalars(
        select(OtpChallenge).where(OtpChallenge.phone == phone, OtpChallenge.consumed_at.is_(None)).with_for_update()
    ).all()
    for challenge in previous:
        challenge.consumed_at = now

    code = new_otp_code()
    challenge = OtpChallenge(
        phone=phone,
        full_name_hint=body.full_name.strip() if body.full_name and body.full_name.strip() else None,
        code_hash=hash_secret(code, pepper=settings.otp_pepper),
        ip=ip,
        attempts=0,
        max_attempts=5,
        expires_at=now + timedelta(seconds=OTP_TTL_SECONDS),
    )
    db.add(challenge)
    db.flush()
    send_sms_otp(settings, phone, code)
    write_audit(
        db,
        None,
        "auth.member_otp_requested",
        entity_type="otp_challenge",
        entity_id=challenge.id,
        after={"phone_last_four": phone[-4:]},
        request_id=request_id(request),
        ip=ip,
    )
    result: dict[str, Any] = {
        "message": "A sign-in code has been requested.",
        "resend_after": OTP_RESEND_SECONDS,
        "expires_in": OTP_TTL_SECONDS,
    }
    if settings.is_development and sms_is_dev(settings):
        result["dev_notice"] = "Development SMS is disabled; configure an SMS provider or use password sign-in."
    return result


@router.post("/auth/member/otp/verify")
def member_otp_verify(
    body: OtpVerifyBody,
    request: Request,
    response: Response,
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    settings = get_settings()
    verify_origin(request, settings)
    try:
        phone = normalize_phone(body.phone)
    except ValueError as exc:
        raise unprocessable("INVALID_PHONE", str(exc)) from exc

    ip = client_ip(request)
    ratelimit.rate_limit(f"otpverify:ip:{ip}", 60, 900)
    challenge = db.scalar(
        select(OtpChallenge)
        .where(OtpChallenge.phone == phone, OtpChallenge.consumed_at.is_(None))
        .order_by(OtpChallenge.created_at.desc())
        .with_for_update()
    )
    if challenge is None:
        raise unauthorized("The sign-in code is invalid or expired.", "OTP_INVALID")
    now = utcnow()
    if challenge.expires_at <= now:
        challenge.consumed_at = now
        db.commit()
        raise unauthorized("That sign-in code has expired. Request a new one.", "OTP_EXPIRED")
    if challenge.attempts >= challenge.max_attempts:
        raise unauthorized("Too many incorrect codes. Request a new one.", "OTP_ATTEMPTS_EXCEEDED")

    remote_valid = sms_verify_code(settings, phone, body.code)
    valid = remote_valid if remote_valid is not None else verify_secret(challenge.code_hash, body.code, pepper=settings.otp_pepper)
    if not valid:
        challenge.attempts += 1
        attempts_left = max(challenge.max_attempts - challenge.attempts, 0)
        db.commit()
        if attempts_left == 0:
            raise unauthorized("Too many incorrect codes. Request a new one.", "OTP_ATTEMPTS_EXCEEDED")
        raise AppError(401, "OTP_INVALID", "The sign-in code is incorrect.", {"attempts_left": attempts_left})

    challenge.consumed_at = now
    user = db.scalar(select(User).where(User.phone == phone))
    is_new_user = user is None
    if user is None:
        if not challenge.full_name_hint:
            db.commit()
            raise conflict("PROFILE_REQUIRED", "Add your name to finish creating your member account.", {"fields": ["full_name"]})
        user = User(
            role=Role.MEMBER.value,
            status="ACTIVE",
            full_name=challenge.full_name_hint,
            phone=phone,
            email=None,
        )
        db.add(user)
        db.flush()
        db.add(MemberProfile(user_id=user.id))
    elif user.role != Role.MEMBER.value or user.status != "ACTIVE":
        db.commit()
        raise unauthorized("The sign-in code is invalid or expired.", "OTP_INVALID")
    elif user.must_change_password:
        db.commit()
        raise AppError(403, "PASSWORD_CHANGE_REQUIRED", "Sign in with your club-issued password and set a new password.")

    user.last_login_at = now
    session, raw_token, csrf = create_session(db, user, "MEMBER", request)
    profile = db.get(MemberProfile, user.id)
    write_audit(
        db,
        user,
        "auth.member_otp_login",
        entity_type="user",
        entity_id=user.id,
        after={"is_new_user": is_new_user},
        request_id=request_id(request),
        ip=ip,
    )
    set_session_cookies(response, "MEMBER", raw_token, csrf, settings)
    return {
        "user": _public_auth_user(db, user),
        "session_expires_at": dt(session.expires_at),
        "is_new_user": is_new_user,
        "has_profile": profile is not None,
    }


@router.get("/auth/member/session")
def member_session(
    ctx: AuthContext = Depends(require_member_session),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return {
        "user": _public_auth_user(db, ctx.user),
        "must_change_password": bool(ctx.user.must_change_password),
        "session_id": str(ctx.session.id),
        "expires_at": dt(ctx.session.expires_at),
    }


@router.post("/auth/member/change-password")
def member_change_password(
    body: MemberChangePasswordBody,
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_member_session),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    if not verify_password(ctx.user.password_hash, body.current_password):
        raise AppError(400, "INVALID_CURRENT_PASSWORD", "The current password is incorrect.")
    valid, reason = validate_new_member_password(
        body.new_password,
        body.current_password,
        username=ctx.user.username,
        full_name=ctx.user.full_name,
    )
    if not valid:
        raise unprocessable("WEAK_PASSWORD", reason or "Choose a stronger password.")

    settings = get_settings()
    now = utcnow()
    ctx.user.password_hash = hash_password(body.new_password)
    ctx.user.must_change_password = False
    ctx.user.password_changed_at = now
    sessions_revoked = revoke_all_sessions(db, ctx.user.id, audience="MEMBER")
    session, raw_token, csrf = create_session(db, ctx.user, "MEMBER", request)
    write_audit(
        db,
        ctx.user,
        "auth.member_password_changed",
        entity_type="user",
        entity_id=ctx.user.id,
        after={"must_change_password": False, "sessions_revoked": sessions_revoked},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    set_session_cookies(response, "MEMBER", raw_token, csrf, settings)
    return {
        "user": _public_auth_user(db, ctx.user),
        "must_change_password": False,
        "session_expires_at": dt(session.expires_at),
    }


@router.post("/auth/member/logout", status_code=204)
def member_logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_member_session),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    revoke_session(ctx.session)
    write_audit(db, ctx.user, "auth.member_logout", entity_type="session", entity_id=ctx.session.id, request_id=request_id(request), ip=client_ip(request))
    clear_session_cookies(response, "MEMBER", get_settings())
    response.status_code = 204
    return response


@router.post("/auth/owner/login")
def owner_login(
    body: OwnerLoginBody,
    request: Request,
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    settings = get_settings()
    verify_origin(request, settings)
    ip = client_ip(request)
    ratelimit.rate_limit(f"ownerlogin:ip:{ip}", 20, 900)
    email = body.email.strip().lower()
    ratelimit.rate_limit(f"ownerlogin:email:{email}", 10, 900)
    user = db.scalar(
        select(User)
        .where(
            func.lower(User.email) == email,
            User.role.in_((Role.OWNER.value, Role.SUPER_ADMIN.value)),
        )
        .with_for_update()
    )
    if user is None or user.status != "ACTIVE" or not verify_password(user.password_hash, body.password):
        _auth_failure(db, request, "auth.owner_login_failed", user=user)
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")

    now = utcnow()
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    previous = db.scalars(
        select(OwnerLoginChallenge)
        .where(OwnerLoginChallenge.user_id == user.id, OwnerLoginChallenge.consumed_at.is_(None))
        .with_for_update()
    ).all()
    for row in previous:
        row.consumed_at = now

    needs_enrollment = user.totp_enrolled_at is None or not user.totp_secret_enc
    if needs_enrollment:
        if user.totp_secret_enc:
            secret = decrypt_value(user.totp_secret_enc, _totp_key(settings))
        else:
            secret = new_totp_secret()
            user.totp_secret_enc = encrypt_value(secret, _totp_key(settings))
    else:
        secret = ""

    raw_challenge = new_token()
    challenge = OwnerLoginChallenge(
        user_id=user.id,
        token_hash=sha256_hex(raw_challenge),
        expires_at=now + timedelta(seconds=OWNER_CHALLENGE_SECONDS),
    )
    db.add(challenge)
    db.flush()
    enrollment = (
        {"secret": secret, "otpauth_uri": totp_provisioning_uri(secret, email)}
        if needs_enrollment
        else None
    )
    return {
        "mfa_required": True,
        "challenge_token": raw_challenge,
        "expires_at": dt(challenge.expires_at),
        "totp_enrollment": enrollment,
    }


@router.post("/auth/owner/login/totp")
def owner_login_totp(
    body: OwnerTotpBody,
    request: Request,
    response: Response,
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    settings = get_settings()
    verify_origin(request, settings)
    ip = client_ip(request)
    challenge_hash = sha256_hex(body.challenge_token)
    ratelimit.rate_limit(f"ownertotp:ip:{ip}", 30, 900)
    ratelimit.rate_limit(f"ownertotp:challenge:{challenge_hash}", 10, OWNER_CHALLENGE_SECONDS)
    challenge = db.scalar(
        select(OwnerLoginChallenge)
        .where(OwnerLoginChallenge.token_hash == challenge_hash)
        .with_for_update()
    )
    now = utcnow()
    if challenge is None or challenge.consumed_at is not None or challenge.expires_at <= now:
        raise unauthorized("Your sign-in challenge expired. Start again.", "CHALLENGE_EXPIRED")
    user = db.scalar(select(User).where(User.id == challenge.user_id).with_for_update())
    if user is None or user.status != "ACTIVE" or not user.totp_secret_enc:
        raise unauthorized("Your sign-in challenge expired. Start again.", "CHALLENGE_EXPIRED")
    try:
        secret = decrypt_value(user.totp_secret_enc, _totp_key(settings))
    except RuntimeError as exc:
        raise AppError(503, "AUTHENTICATOR_UNAVAILABLE", "The authenticator could not be verified. Contact the Super Admin.") from exc

    step = verify_totp_step(secret, body.code, now=now, last_step=_last_totp_step(db, user.id))
    if step is None:
        _auth_failure(db, request, "auth.owner_totp_failed", user=user, entity_type="owner_login_challenge")
        db.commit()
        raise unauthorized("The authenticator code is incorrect or has already been used.", "INVALID_TOTP")

    challenge.last_totp_step = step
    challenge.consumed_at = now
    if user.totp_enrolled_at is None:
        user.totp_enrolled_at = now
    user.last_login_at = now
    session, raw_token, csrf = create_session(db, user, "OWNER", request)
    write_audit(db, user, "auth.owner_login", entity_type="user", entity_id=user.id, request_id=request_id(request), ip=ip)
    set_session_cookies(response, "OWNER", raw_token, csrf, settings)
    return {"user": _public_auth_user(db, user), "session_expires_at": dt(session.expires_at)}


@router.get("/auth/owner/session")
def owner_session(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    reauth_valid = False
    try:
        require_recent_reauth(ctx, db)
        reauth_valid = True
    except AppError as exc:
        if exc.code != "REAUTH_REQUIRED":
            raise
    return {
        "user": _public_auth_user(db, ctx.user),
        "session": {"id": str(ctx.session.id), "expires_at": dt(ctx.session.expires_at)},
        "reauthenticated_at": dt(ctx.user.reauthenticated_at),
        "reauth_valid": reauth_valid,
    }


@router.post("/auth/owner/reauth")
def owner_reauth(
    body: OwnerReauthBody,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    settings = get_settings()
    ip = client_ip(request)
    ratelimit.rate_limit(f"ownerreauth:ip:{ip}", 20, 900)
    ratelimit.rate_limit(f"ownerreauth:user:{ctx.user.id}", 10, 900)
    if not verify_password(ctx.user.password_hash, body.password):
        _auth_failure(db, request, "auth.owner_reauth_failed", user=ctx.user)
        db.commit()
        raise unauthorized("Email, password, or authenticator code is incorrect.", "INVALID_CREDENTIALS")
    if not ctx.user.totp_secret_enc:
        raise unauthorized("Email, password, or authenticator code is incorrect.", "INVALID_TOTP")
    try:
        secret = decrypt_value(ctx.user.totp_secret_enc, _totp_key(settings))
    except RuntimeError as exc:
        raise AppError(503, "AUTHENTICATOR_UNAVAILABLE", "The authenticator could not be verified. Contact the Super Admin.") from exc

    user = db.scalar(select(User).where(User.id == ctx.user.id).with_for_update())
    if user is None:
        raise unauthorized("Owner sign-in required.")
    step = verify_totp_step(secret, body.code, now=utcnow(), last_step=_last_totp_step(db, user.id))
    if step is None:
        _auth_failure(db, request, "auth.owner_reauth_failed", user=user)
        db.commit()
        raise unauthorized("Email, password, or authenticator code is incorrect.", "INVALID_TOTP")

    latest_challenge = db.scalar(
        select(OwnerLoginChallenge)
        .where(OwnerLoginChallenge.user_id == user.id)
        .order_by(OwnerLoginChallenge.created_at.desc())
        .with_for_update()
    )
    if latest_challenge is None:
        raise unauthorized("Owner sign-in required.")
    now = utcnow()
    latest_challenge.last_totp_step = step
    user.reauthenticated_at = now
    write_audit(db, user, "auth.owner_reauthenticated", entity_type="user", entity_id=user.id, request_id=request_id(request), ip=ip)
    return {"reauth_valid": True, "reauthenticated_at": dt(now)}


@router.post("/auth/owner/logout", status_code=204)
def owner_logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    revoke_session(ctx.session)
    write_audit(db, ctx.user, "auth.owner_logout", entity_type="session", entity_id=ctx.session.id, request_id=request_id(request), ip=client_ip(request))
    clear_session_cookies(response, "OWNER", get_settings())
    response.status_code = 204
    return response
