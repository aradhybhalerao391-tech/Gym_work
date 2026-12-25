"""Member-facing endpoints: dashboard, profile, membership, payments, notifications, quotes, devices."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import (
    Announcement,
    Attendance,
    DataRequest,
    FileObject,
    MemberProfile,
    Membership,
    Notification,
    NotificationDevice,
    Payment,
    Quote,
    Refund,
    User,
)
from rg_db.models import Session as AuthSession
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import providers, ratelimit
from ..common import run_idempotent, write_audit
from ..config import get_settings
from ..db import get_db
from ..deps import MEMBER_COOKIE, MEMBER_CSRF_COOKIE, AuthContext, client_ip, request_id, require_member, revoke_all_sessions
from ..errors import not_found, unprocessable
from ..security import derive_dev_fernet_key, encrypt_value, sha256_hex, validate_email
from ..serializers import (
    announcement_out,
    attendance_out,
    data_request_out,
    dt,
    membership_event_out,
    membership_out,
    notification_out,
    payment_out,
    profile_out,
    quote_out,
    refund_out,
)
from ..services import attendance as att_service
from ..services import billing
from ..services import memberships as ms
from ..services.receipts import get_or_create_receipt
from ..timeutil import ist_today, utcnow

router = APIRouter(tags=["member"])


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _profile(db: Session, user: User) -> MemberProfile:
    profile = db.get(MemberProfile, user.id)
    if profile is None:
        profile = MemberProfile(user_id=user.id)
        db.add(profile)
        db.flush()
    return profile


def _refunded_map(db: Session, payment_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    if not payment_ids:
        return {}
    rows = db.execute(
        select(Refund.payment_id, func.coalesce(func.sum(Refund.amount), 0))
        .where(Refund.payment_id.in_(payment_ids), Refund.status.in_(("REQUESTED", "PROCESSING", "PROCESSED")))
        .group_by(Refund.payment_id)
    ).all()
    return {pid: Decimal(total) for pid, total in rows}


def _public_file_url(db: Session, file_id: uuid.UUID | None) -> str | None:
    if file_id is None:
        return None
    f = db.get(FileObject, file_id)
    if f is None:
        return None
    if f.is_public:
        return providers.public_file_url(get_settings(), f.object_key)
    return None


def _device_key() -> str:
    settings = get_settings()
    if settings.device_token_encryption_key:
        return settings.device_token_encryption_key
    return derive_dev_fernet_key(settings.session_secret)


def _quote_of_day(db: Session, profile: MemberProfile) -> dict[str, Any] | None:
    now = utcnow()
    rows = db.scalars(
        select(Quote).where(Quote.active.is_(True), (Quote.publish_at.is_(None)) | (Quote.publish_at <= now)).order_by(Quote.created_at)
    ).all()
    if not rows:
        return None
    q = rows[ist_today().toordinal() % len(rows)]
    out = quote_out(q, language=profile.language, image_url=_public_file_url(db, q.image_file_id))
    return out


def _recent_activity(db: Session, user: User) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    payments = db.scalars(select(Payment).where(Payment.member_user_id == user.id).order_by(Payment.created_at.desc()).limit(4)).all()
    for p in payments:
        label = "Simulated payment" if p.simulated else ("Offline payment" if p.provider == "OFFLINE" else "Payment")
        title = f"{label} {p.status.lower()}"
        if p.status == "CAPTURED":
            title = f"{label} captured — ₹{p.amount:.0f}"
        elif p.status == "FAILED":
            title = f"{label} failed — ₹{p.amount:.0f}"
        items.append({"type": "PAYMENT", "title": title, "detail": p.plan_name or p.purpose.title(), "at": p.captured_at or p.created_at, "link": f"/membership/payments/{p.id}"})
    att_rows = db.scalars(select(Attendance).where(Attendance.member_user_id == user.id).order_by(Attendance.checked_in_at.desc()).limit(4)).all()
    for a in att_rows:
        items.append(
            {
                "type": "ATTENDANCE",
                "title": "Verified gym visit" if a.status == "VERIFIED" else ("Self-reported visit (not verified)" if a.status == "SELF_REPORTED" else f"Attendance {a.status.lower()}"),
                "detail": a.business_date.isoformat(),
                "at": a.checked_in_at,
                "link": "/attendance",
            }
        )
    items.sort(key=lambda i: i["at"], reverse=True)
    out = []
    for i in items[:6]:
        out.append({**i, "at": dt(i["at"])})
    return out


# ---------------------------------------------------------------------------
# Dashboard & profile
# ---------------------------------------------------------------------------


@router.get("/me/dashboard")
def member_dashboard(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    user = ctx.user
    profile = _profile(db, user)
    today = ist_today()
    ms.sync_member_statuses(db, user.id, today)
    summ = ms.summary(db, user.id, today)
    today_state = att_service.today_state(db, user)
    quote = _quote_of_day(db, profile)
    now = utcnow()
    anns = db.scalars(
        select(Announcement).where(Announcement.active.is_(True), Announcement.audience == "MEMBER", (Announcement.expires_at.is_(None)) | (Announcement.expires_at > now)).order_by(Announcement.created_at.desc()).limit(4)
    ).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0
    prompt = today_state["prompt"]
    renewal_blocked = today_state["membership_status"] == "SUSPENDED"
    first_name = user.full_name.split(" ")[0]
    return {
        "greeting_name": first_name,
        "today": today.isoformat(),
        "membership": {
            "current": membership_out(summ["current"], today=today) if summ["current"] else None,
            "effective_status": summ["current_status"],
            "scheduled": membership_out(summ["scheduled"], today=today) if summ["scheduled"] else None,
            "renewal_blocked": renewal_blocked,
        },
        "attendance": {
            "today": attendance_out(today_state["attendance"]) if today_state["attendance"] else None,
            "eligible": today_state["eligible"],
            "membership_status": today_state["membership_status"],
            "prompt": {"id": str(prompt.id), "response": prompt.response} if prompt else None,
            "stats": {k: v for k, v in today_state["stats"].items() if k != "verified_dates"},
        },
        "quote": quote,
        "announcements": [announcement_out(a) for a in anns],
        "recent_activity": _recent_activity(db, user),
        "unread_notifications": int(unread),
    }


@router.get("/me/profile")
def get_profile(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    profile = _profile(db, ctx.user)
    out = profile_out(ctx.user, profile)
    sessions = db.scalars(
        select(AuthSession).where(AuthSession.user_id == ctx.user.id, AuthSession.audience == "MEMBER", AuthSession.revoked_at.is_(None), AuthSession.absolute_expires_at > utcnow()).order_by(AuthSession.created_at.desc())
    ).all()
    out["photo_url"] = _public_file_url(db, profile.photo_file_id)
    out["sessions"] = [
        {"id": str(s.id), "current": s.id == ctx.session.id, "created_at": dt(s.created_at), "last_seen_at": dt(s.last_seen_at), "user_agent": s.user_agent, "ip": s.ip}
        for s in sessions
    ]
    return out


class ProfileUpdateBody(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = None
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=80)
    emergency_contact: str | None = Field(default=None, max_length=120)


@router.patch("/me/profile")
def update_profile(body: ProfileUpdateBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    user = ctx.user
    profile = _profile(db, user)
    if "full_name" in body.model_fields_set:
        if not body.full_name or len(body.full_name.strip()) < 2:
            raise unprocessable("INVALID_NAME", "Enter your full name (at least 2 characters).")
        user.full_name = body.full_name.strip()
    if "email" in body.model_fields_set:
        if body.email:
            try:
                profile.email = validate_email(body.email)
            except ValueError as exc:
                raise unprocessable("INVALID_EMAIL", str(exc)) from exc
        else:
            profile.email = None
    if "date_of_birth" in body.model_fields_set:
        if body.date_of_birth and body.date_of_birth >= ist_today():
            raise unprocessable("INVALID_DATE", "Date of birth must be in the past.")
        profile.date_of_birth = body.date_of_birth
    for field in ("gender", "address", "city", "emergency_contact"):
        if field in body.model_fields_set:
            value = getattr(body, field)
            setattr(profile, field, (value or "").strip() or None)
    profile.updated_at = utcnow()
    write_audit(db, user, "member.profile_updated", entity_type="user", entity_id=user.id, after={"fields": sorted(body.model_fields_set)}, request_id=request_id(request), ip=client_ip(request))
    return profile_out(user, profile)


class PreferencesBody(BaseModel):
    language: Literal["EN", "HI", "MR", "HINGLISH"] | None = None
    leaderboard_opt_in: bool | None = None
    leaderboard_name: str | None = Field(default=None, max_length=24)
    progress_sharing: Literal["PRIVATE", "SUMMARY", "PHOTOS"] | None = None
    push_opt_in: bool | None = None
    whatsapp_opt_in: bool | None = None
    sms_opt_in: bool | None = None
    email_opt_in: bool | None = None
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)


@router.patch("/me/profile/preferences")
def update_preferences(body: PreferencesBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    user = ctx.user
    profile = _profile(db, user)
    fields = body.model_fields_set
    if "leaderboard_name" in fields and body.leaderboard_name is not None:
        name = body.leaderboard_name.strip()
        if len(name) < 2 or len(name) > 24:
            raise unprocessable("INVALID_LEADERBOARD_NAME", "Display name must be 2–24 characters.")
        if "@" in name or sum(ch.isdigit() for ch in name) >= 6:
            raise unprocessable("INVALID_LEADERBOARD_NAME", "Display name cannot be a phone number or email.")
        profile.leaderboard_name = name
    if "leaderboard_opt_in" in fields and body.leaderboard_opt_in is not None:
        if body.leaderboard_opt_in and not (profile.leaderboard_name or "").strip():
            raise unprocessable("LEADERBOARD_NAME_REQUIRED", "Choose a display name before joining the leaderboard.")
        profile.leaderboard_opt_in = body.leaderboard_opt_in
    before_sharing = profile.progress_sharing
    if "progress_sharing" in fields and body.progress_sharing is not None:
        profile.progress_sharing = body.progress_sharing
    if "language" in fields and body.language is not None:
        profile.language = body.language
    if "push_opt_in" in fields and body.push_opt_in is not None:
        profile.push_opt_in = body.push_opt_in
    if "whatsapp_opt_in" in fields and body.whatsapp_opt_in is not None:
        if body.whatsapp_opt_in and not profile.whatsapp_opt_in:
            profile.whatsapp_opted_in_at = utcnow()
        elif not body.whatsapp_opt_in:
            profile.whatsapp_opted_in_at = None
        profile.whatsapp_opt_in = body.whatsapp_opt_in
    if "sms_opt_in" in fields and body.sms_opt_in is not None:
        profile.sms_opt_in = body.sms_opt_in
    if "email_opt_in" in fields and body.email_opt_in is not None:
        profile.email_opt_in = body.email_opt_in
    if "quiet_hours_start" in fields:
        profile.quiet_hours_start = body.quiet_hours_start
    if "quiet_hours_end" in fields:
        profile.quiet_hours_end = body.quiet_hours_end
    profile.updated_at = utcnow()
    if profile.progress_sharing != before_sharing:
        write_audit(db, user, "member.progress_sharing_changed", entity_type="user", entity_id=user.id, before={"progress_sharing": before_sharing}, after={"progress_sharing": profile.progress_sharing}, request_id=request_id(request), ip=client_ip(request))
    return profile_out(user, profile)


@router.post("/me/profile/photo/{file_id}")
def set_profile_photo(file_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    f = db.get(FileObject, file_id)
    if f is None or f.owner_user_id != ctx.user.id or f.purpose != "MEMBER_PHOTO" or f.status != "READY":
        raise not_found("Uploaded photo not found.")
    profile = _profile(db, ctx.user)
    profile.photo_file_id = f.id
    profile.updated_at = utcnow()
    return {"photo_file_id": str(f.id), "photo_url": providers.public_file_url(get_settings(), f.object_key) if f.is_public else None}


class DeviceBody(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    platform: str = Field(default="WEB", max_length=24)


@router.post("/me/devices", status_code=201)
def register_device(body: DeviceBody, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    token_hash = sha256_hex(body.token)
    existing = db.scalar(select(NotificationDevice).where(NotificationDevice.token_hash == token_hash))
    if existing is not None:
        existing.user_id = ctx.user.id
        existing.revoked_at = None
        existing.token_enc = encrypt_value(body.token, _device_key())
        existing.platform = body.platform.upper()[:24]
        db.flush()
        return {"id": str(existing.id), "platform": existing.platform}
    dev = NotificationDevice(user_id=ctx.user.id, token_hash=token_hash, token_enc=encrypt_value(body.token, _device_key()), platform=body.platform.upper()[:24])
    db.add(dev)
    db.flush()
    return {"id": str(dev.id), "platform": dev.platform}


@router.delete("/me/devices/{device_id}", status_code=204)
def unregister_device(device_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> Response:
    dev = db.get(NotificationDevice, device_id)
    if dev is None or dev.user_id != ctx.user.id:
        raise not_found("Device not found.")
    dev.revoked_at = utcnow()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


@router.delete("/me/sessions/{session_id}", status_code=204)
def revoke_own_session(session_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> Response:
    s = db.get(AuthSession, session_id)
    if s is None or s.user_id != ctx.user.id or s.audience != "MEMBER":
        raise not_found("Session not found.")
    s.revoked_at = utcnow()
    return Response(status_code=204)


@router.post("/me/sessions/revoke-all", status_code=204)
def revoke_all(request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> Response:
    count = revoke_all_sessions(db, ctx.user.id, audience="MEMBER")
    write_audit(db, ctx.user, "auth.member_revoke_all", entity_type="user", entity_id=ctx.user.id, after={"revoked": count}, request_id=request_id(request), ip=client_ip(request))
    resp = Response(status_code=204)
    resp.delete_cookie(MEMBER_COOKIE, path="/")
    resp.delete_cookie(MEMBER_CSRF_COOKIE, path="/")
    return resp


# ---------------------------------------------------------------------------
# Membership & payments
# ---------------------------------------------------------------------------


@router.get("/me/membership")
def get_membership(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    today = ist_today()
    ms.sync_member_statuses(db, ctx.user.id, today)
    summ = ms.summary(db, ctx.user.id, today)
    history = []
    for m, eff in summ["history"]:
        out = membership_out(m, today=today)
        out["effective_status"] = eff
        history.append(out)
    return {
        "current": membership_out(summ["current"], today=today) if summ["current"] else None,
        "effective_status": summ["current_status"],
        "scheduled": membership_out(summ["scheduled"], today=today) if summ["scheduled"] else None,
        "history": history,
        "renewal": ms.renewal_quote(db, ctx.user.id, today),
        "today": today.isoformat(),
    }


@router.get("/me/membership/{membership_id}/events")
def my_membership_events(membership_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    m = db.get(Membership, membership_id)
    if m is None or m.member_user_id != ctx.user.id:
        raise not_found("Membership not found.")
    from rg_db.models import MembershipEvent

    events = db.scalars(select(MembershipEvent).where(MembershipEvent.membership_id == m.id).order_by(MembershipEvent.created_at.desc())).all()
    return {"data": [membership_event_out(e) for e in events]}


def _own_payment(db: Session, member_id: uuid.UUID, payment_id: uuid.UUID) -> Payment:
    p = db.get(Payment, payment_id)
    if p is None or p.member_user_id != member_id:
        raise not_found("Payment not found.")
    return p


@router.get("/me/payments")
def list_my_payments(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = db.scalars(select(Payment).where(Payment.member_user_id == ctx.user.id).order_by(Payment.created_at.desc()).offset(offset).limit(limit + 1)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    refunds = _refunded_map(db, [p.id for p in rows])
    return {"data": [payment_out(p, refunded=refunds.get(p.id)) for p in rows], "page": {"next_cursor": str(offset + limit) if has_more else None, "has_more": has_more}}


@router.get("/me/payments/{payment_id}")
def get_my_payment(payment_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = _own_payment(db, ctx.user.id, payment_id)
    refunds = db.scalars(select(Refund).where(Refund.payment_id == p.id).order_by(Refund.created_at.desc())).all()
    refunded = sum((Decimal(r.amount) for r in refunds if r.status in ("REQUESTED", "PROCESSING", "PROCESSED")), Decimal("0"))
    out = payment_out(p, refunded=refunded)
    out["refunds"] = [refund_out(r) for r in refunds]
    if p.membership_id:
        m = db.get(Membership, p.membership_id)
        out["membership"] = membership_out(m) if m else None
    return out


@router.get("/me/payments/{payment_id}/receipt")
def my_payment_receipt(payment_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = _own_payment(db, ctx.user.id, payment_id)
    f, url = get_or_create_receipt(db, p, ctx.user)
    return {"file_id": str(f.id), "url": url, "expires_in": get_settings().storage_signed_url_ttl_seconds, "content_type": "application/pdf"}


class CreateOrderBody(BaseModel):
    plan_code: str = Field(min_length=2, max_length=32)


@router.post("/me/payments/orders", status_code=201)
def create_order(
    body: CreateOrderBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    ratelimit.rate_limit(f"payorder:{ctx.user.id}", 20, 600)
    code = body.plan_code.strip().upper()

    def handler() -> tuple[int, Any]:
        return 201, billing.create_membership_order(db, ctx.user, code)

    status_code, payload, replayed = run_idempotent(
        db, key=idempotency_key, user_id=ctx.user.id, endpoint="POST /me/payments/orders", payload={"plan_code": code}, handler=handler
    )
    response.status_code = status_code
    if isinstance(payload, dict):
        payload = {**payload, "idempotent_replay": replayed}
    return payload


class VerifyBody(BaseModel):
    razorpay_order_id: str = Field(min_length=4, max_length=120)
    razorpay_payment_id: str = Field(min_length=4, max_length=120)
    razorpay_signature: str = Field(min_length=10, max_length=256)


@router.post("/me/payments/verify")
def verify_payment(body: VerifyBody, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    ratelimit.rate_limit(f"payverify:{ctx.user.id}", 60, 600)
    return billing.verify_razorpay_payment(
        db,
        ctx.user,
        razorpay_order_id=body.razorpay_order_id,
        razorpay_payment_id=body.razorpay_payment_id,
        razorpay_signature=body.razorpay_signature,
    )


class SimulateBody(BaseModel):
    outcome: Literal["success", "failure", "pending"] = "success"


@router.post("/me/payments/{payment_id}/simulate")
def simulate_payment(payment_id: uuid.UUID, body: SimulateBody, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return billing.simulate_payment(db, ctx.user, payment_id, body.outcome)


# ---------------------------------------------------------------------------
# Notifications, quotes, announcements, activity, data requests
# ---------------------------------------------------------------------------


@router.get("/me/notifications")
def list_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = db.scalars(select(Notification).where(Notification.user_id == ctx.user.id).order_by(Notification.created_at.desc()).offset(offset).limit(limit + 1)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))) or 0
    return {"data": [notification_out(n) for n in rows], "unread": int(unread), "page": {"next_cursor": str(offset + limit) if has_more else None, "has_more": has_more}}


@router.post("/me/notifications/{notification_id}/read")
def read_notification(notification_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != ctx.user.id:
        raise not_found("Notification not found.")
    if n.read_at is None:
        n.read_at = utcnow()
    return notification_out(n)


@router.post("/me/notifications/read-all")
def read_all_notifications(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = db.scalars(select(Notification).where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))).all()
    now = utcnow()
    for n in rows:
        n.read_at = now
    return {"marked": len(rows)}


@router.get("/me/quotes/today")
def quote_today(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    profile = _profile(db, ctx.user)
    return {"quote": _quote_of_day(db, profile)}


@router.get("/me/announcements")
def my_announcements(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    now = utcnow()
    rows = db.scalars(
        select(Announcement).where(Announcement.active.is_(True), Announcement.audience == "MEMBER", (Announcement.expires_at.is_(None)) | (Announcement.expires_at > now)).order_by(Announcement.created_at.desc())
    ).all()
    return {"data": [announcement_out(a) for a in rows]}


@router.get("/me/activity")
def my_activity(limit: int = Query(default=20, ge=1, le=50), ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"data": _recent_activity(db, ctx.user)[:limit]}


@router.get("/me/leaderboard")
def my_leaderboard(period: Literal["week", "month"] = "week", ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    data = att_service.leaderboard(db, period)
    profile = _profile(db, ctx.user)
    data["me"] = {"opt_in": profile.leaderboard_opt_in, "display_name": profile.leaderboard_name}
    return data


@router.get("/me/data-requests")
def my_data_requests(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = db.scalars(select(DataRequest).where(DataRequest.member_user_id == ctx.user.id).order_by(DataRequest.created_at.desc())).all()
    return {"data": [data_request_out(r) for r in rows]}


class DataRequestBody(BaseModel):
    type: Literal["ACCESS", "CORRECTION", "ERASURE"]
    details: str | None = Field(default=None, max_length=1000)


@router.post("/me/data-requests", status_code=202)
def create_data_request(body: DataRequestBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    existing = db.scalar(select(DataRequest).where(DataRequest.member_user_id == ctx.user.id, DataRequest.type == body.type, DataRequest.status.in_(("OPEN", "IN_PROGRESS"))))
    if existing is not None:
        return data_request_out(existing)
    row = DataRequest(member_user_id=ctx.user.id, type=body.type, details=(body.details or "").strip() or None, status="OPEN")
    db.add(row)
    db.flush()
    write_audit(db, ctx.user, "member.data_request_created", entity_type="data_request", entity_id=row.id, after={"type": body.type}, request_id=request_id(request), ip=client_ip(request))
    return data_request_out(row)
