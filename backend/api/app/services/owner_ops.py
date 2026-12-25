"""Owner operational queries: members, plans, payments, audit logs, settings, users, data requests."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from rg_db.models import (
    Attendance,
    AuditLog,
    DataRequest,
    MemberProfile,
    Membership,
    MembershipEvent,
    MerchOrder,
    NotificationDevice,
    Payment,
    PaymentWebhookEvent,
    Plan,
    ProblemReport,
    Refund,
    SystemSetting,
    User,
)
from rg_db.models import Session as AuthSession
from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.orm import Session

from .. import cache
from ..common import get_all_settings, get_setting, write_audit
from ..config import get_settings
from ..deps import revoke_all_sessions
from ..errors import conflict, not_found, unprocessable
from ..security import hash_password, new_temporary_password, normalize_phone, normalize_username, validate_email
from ..serializers import audit_out, data_request_out, dt, membership_event_out, membership_out, payment_out, profile_out, refund_out, user_public
from ..timeutil import ensure_utc, ist_today, utcnow
from . import attendance as att_service
from . import billing
from . import memberships as ms
from .billing import notify

ALLOWED_SETTINGS: dict[str, tuple[type, int | None, int | None]] = {
    "grace_days": (int, 0, 30),
    "qr_ttl_seconds": (int, 15, 600),
    "self_report_cutoff_hour": (int, 12, 23),
    "self_report_enabled": (bool, None, None),
    "crowd_min_weeks": (int, 1, 52),
    "crowd_min_records": (int, 10, 200000),
    "merch_reservation_hours": (int, 1, 720),
    "member_idle_days": (int, 1, 365),
    "member_absolute_days": (int, 1, 365),
    "owner_idle_minutes": (int, 5, 1440),
    "owner_absolute_hours": (int, 1, 72),
    "reauth_window_minutes": (int, 1, 60),
}


def _dec(value: Any) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


def _member_or_404(db: Session, member_id: uuid.UUID) -> User:
    u = db.get(User, member_id)
    if u is None or u.role != "MEMBER":
        raise not_found("Member not found.")
    return u


# ---------------------------------------------------------------------------
# Members
# ---------------------------------------------------------------------------


def _current_effective_from_rows(rows: list[Membership], today: date) -> tuple[Membership | None, str, Membership | None]:
    current: Membership | None = None
    current_eff: str | None = None
    scheduled: Membership | None = None
    ordered = sorted(rows, key=lambda m: (m.starts_on, m.created_at), reverse=True)
    for m in ordered:
        eff = ms.effective_status(m, today)
        if (eff == "ACTIVE" and current_eff != "SUSPENDED") or (eff == "SUSPENDED" and current is None):
            current, current_eff = m, eff
        elif eff == "SCHEDULED" and scheduled is None:
            scheduled = m
    if current is None:
        expired = [m for m in ordered if ms.effective_status(m, today) == "EXPIRED"]
        if expired:
            current, current_eff = expired[0], "EXPIRED"
    return current, current_eff or "NONE", scheduled


def _current_effective(db: Session, member_id: uuid.UUID, today: date) -> tuple[Membership | None, str, Membership | None]:
    return _current_effective_from_rows(ms.member_memberships(db, member_id), today)


def _member_summary_from_preloaded(
    user: User,
    profile: MemberProfile | None,
    memberships: list[Membership],
    today: date,
) -> dict[str, Any]:
    current, eff, scheduled = _current_effective_from_rows(memberships, today)
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "phone": user.phone,
        "email": (profile.email if profile and profile.email else user.email),
        "username": user.username,
        "must_change_password": bool(user.must_change_password),
        "status": user.status,
        "joined_at": user.created_at.isoformat().replace("+00:00", "Z") if user.created_at else None,
        "last_login_at": user.last_login_at.isoformat().replace("+00:00", "Z") if user.last_login_at else None,
        "effective_status": eff,
        "membership": membership_out(current, today=today) if current else None,
        "scheduled": membership_out(scheduled, today=today) if scheduled else None,
    }


def member_summary(db: Session, user: User, today: date | None = None) -> dict[str, Any]:
    today = today or ist_today()
    profile = db.get(MemberProfile, user.id)
    memberships = ms.member_memberships(db, user.id)
    return _member_summary_from_preloaded(user, profile, memberships, today)


def _load_memberships_by_user(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Membership]]:
    if not user_ids:
        return {}
    by_user: dict[uuid.UUID, list[Membership]] = {uid: [] for uid in user_ids}
    for m in db.scalars(select(Membership).where(Membership.member_user_id.in_(user_ids))).all():
        by_user.setdefault(m.member_user_id, []).append(m)
    return by_user


def list_members(
    db: Session,
    *,
    query: str | None = None,
    membership_status: str | None = None,
    plan_code: str | None = None,
    joined_from: date | None = None,
    joined_to: date | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    today = ist_today()
    base_stmt = select(User, MemberProfile).outerjoin(MemberProfile, MemberProfile.user_id == User.id).where(User.role == "MEMBER")
    filters = []
    if query:
        q = f"%{query.strip()}%"
        digits = re.sub(r"\D", "", query)
        conds = [User.full_name.ilike(q), User.phone.ilike(q), MemberProfile.email.ilike(q), User.username.ilike(q)]
        if len(digits) >= 3:
            conds.append(User.phone.ilike(f"%{digits[-10:] if len(digits) >= 10 else digits}%"))
        filters.append(or_(*conds))
    if joined_from:
        filters.append(User.created_at >= datetime.combine(joined_from, datetime.min.time(), tzinfo=ensure_utc(utcnow()).tzinfo))
    if joined_to:
        from ..timeutil import ist_day_bounds_utc

        _, end_utc = ist_day_bounds_utc(joined_to)
        filters.append(User.created_at < end_utc)
    if filters:
        base_stmt = base_stmt.where(*filters)

    wanted_status = (membership_status or "").upper() or None
    wanted_plan = (plan_code or "").upper() or None

    # Fast SQL pagination when no derived membership-status/plan filter is requested.
    if not wanted_status and not wanted_plan:
        count_stmt = select(func.count(User.id)).select_from(User).outerjoin(MemberProfile, MemberProfile.user_id == User.id).where(User.role == "MEMBER")
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(db.scalar(count_stmt) or 0)
        page_rows = list(db.execute(base_stmt.order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(limit)).all())
        memberships_by_user = _load_memberships_by_user(db, [u.id for u, _ in page_rows])
        page = [_member_summary_from_preloaded(u, profile, memberships_by_user.get(u.id, []), today) for u, profile in page_rows]
        return {"data": page, "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}

    # Batch-load memberships in a single query instead of N+1 per user.
    rows = list(db.execute(base_stmt.order_by(User.created_at.desc(), User.id.desc())).all())
    memberships_by_user = _load_memberships_by_user(db, [u.id for u, _ in rows])
    filtered: list[dict[str, Any]] = []
    for u, profile in rows:
        user_memberships = memberships_by_user.get(u.id, [])
        current, eff, scheduled = _current_effective_from_rows(user_memberships, today)
        if wanted_status:
            if wanted_status == "NONE":
                if current is not None or scheduled is not None:
                    continue
            elif eff != wanted_status:
                continue
        if wanted_plan:
            plans = {m.plan_code for m in user_memberships}
            if wanted_plan not in plans:
                continue
        filtered.append(_member_summary_from_preloaded(u, profile, user_memberships, today))
    total = len(filtered)
    page = filtered[offset : offset + limit]
    return {"data": page, "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}


def member_detail(db: Session, member_id: uuid.UUID) -> dict[str, Any]:
    user = _member_or_404(db, member_id)
    today = ist_today()
    profile = db.get(MemberProfile, user.id)
    if profile is None:
        profile = MemberProfile(user_id=user.id)
        db.add(profile)
        db.flush()
    rows = ms.member_memberships(db, user.id)
    history = []
    for m in sorted(rows, key=lambda r: (r.starts_on, r.created_at), reverse=True):
        out = membership_out(m, today=today)
        out["effective_status"] = ms.effective_status(m, today)
        history.append(out)
    stats = att_service.streak_stats(db, user.id, today)
    recent_att = list(db.scalars(select(Attendance).where(Attendance.member_user_id == user.id).order_by(Attendance.business_date.desc()).limit(10)).all())
    pay_rows = list(db.scalars(select(Payment).where(Payment.member_user_id == user.id).order_by(Payment.created_at.desc())).all())
    captured_total = sum((Decimal(p.amount) for p in pay_rows if p.status in ("CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED")), Decimal("0"))
    refunded_total = sum((Decimal(r.amount) for r in db.scalars(select(Refund).where(Refund.payment_id.in_([p.id for p in pay_rows]), Refund.status.in_(("REQUESTED", "PROCESSING", "PROCESSED")))).all()), Decimal("0")) if pay_rows else Decimal("0")
    reports_count = int(db.scalar(select(func.count()).select_from(ProblemReport).where(ProblemReport.member_user_id == user.id)) or 0)
    open_reports = int(db.scalar(select(func.count()).select_from(ProblemReport).where(ProblemReport.member_user_id == user.id, ProblemReport.status.in_(("OPEN", "IN_REVIEW")))) or 0)
    orders_count = int(db.scalar(select(func.count()).select_from(MerchOrder).where(MerchOrder.member_user_id == user.id)) or 0)
    scheduled = [h for h in history if h["effective_status"] == "SCHEDULED"]
    active = [h for h in history if h["effective_status"] in ("ACTIVE", "SUSPENDED")]
    now = utcnow()
    active_sessions = int(
        db.scalar(
            select(func.count())
            .select_from(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.audience == "MEMBER",
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                AuthSession.absolute_expires_at > now,
            )
        )
        or 0
    )
    return {
        "member": member_summary(db, user, today),
        "account": {
            "username": user.username,
            "must_change_password": bool(user.must_change_password),
            "has_password": bool(user.password_hash),
            "password_changed_at": dt(user.password_changed_at),
            "active_sessions": active_sessions,
        },
        "profile": profile_out(user, profile),
        "memberships": {"current": active[0] if active else (history[0] if history else None), "scheduled": scheduled[0] if scheduled else None, "history": history},
        "attendance": {
            "current_streak": stats["current_streak"],
            "longest_streak": stats["longest_streak"],
            "verified_total": stats["verified_total"],
            "week_verified": stats["week_verified"],
            "month_verified": stats["month_verified"],
            "month_self_reported": stats["month_self_reported"],
            "recent": [
                {"id": str(a.id), "business_date": a.business_date.isoformat(), "status": a.status, "method": a.method, "checked_in_at": a.checked_in_at.isoformat().replace("+00:00", "Z") if a.checked_in_at else None}
                for a in recent_att
            ],
        },
        "payments": {
            "count": len(pay_rows),
            "captured_total": _dec(captured_total),
            "refunded_total": _dec(refunded_total),
            "last_payment_at": (pay_rows[0].captured_at or pay_rows[0].created_at).isoformat().replace("+00:00", "Z") if pay_rows else None,
        },
        "reports": {"total": reports_count, "open": open_reports},
        "merchandise": {"orders_count": orders_count},
        "progress_sharing": profile.progress_sharing,
        "notes": profile.notes,
    }


def member_attendance(db: Session, member_id: uuid.UUID, date_from: date | None, date_to: date | None) -> list[Attendance]:
    _member_or_404(db, member_id)
    today = ist_today()
    start = date_from or (today - timedelta(days=89))
    end = date_to or today
    if start > end:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (end - start).days > 366:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 366 days.")
    return list(
        db.scalars(
            select(Attendance).where(Attendance.member_user_id == member_id, Attendance.business_date >= start, Attendance.business_date <= end).order_by(Attendance.business_date.desc())
        ).all()
    )


def member_memberships_with_events(db: Session, member_id: uuid.UUID) -> list[dict[str, Any]]:
    _member_or_404(db, member_id)
    today = ist_today()
    out = []
    for m in sorted(ms.member_memberships(db, member_id), key=lambda r: (r.starts_on, r.created_at), reverse=True):
        d = membership_out(m, today=today)
        d["effective_status"] = ms.effective_status(m, today)
        events = db.scalars(select(MembershipEvent).where(MembershipEvent.membership_id == m.id).order_by(MembershipEvent.created_at.desc())).all()
        d["events"] = [membership_event_out(e) for e in events]
        out.append(d)
    return out


def member_payments(db: Session, member_id: uuid.UUID) -> list[dict[str, Any]]:
    _member_or_404(db, member_id)
    rows = list(db.scalars(select(Payment).where(Payment.member_user_id == member_id).order_by(Payment.created_at.desc())).all())
    if not rows:
        return []
    refund_rows = db.execute(
        select(Refund.payment_id, func.coalesce(func.sum(Refund.amount), 0))
        .where(Refund.payment_id.in_([p.id for p in rows]), Refund.status.in_(("REQUESTED", "PROCESSING", "PROCESSED")))
        .group_by(Refund.payment_id)
    ).all()
    refunds = {pid: Decimal(total) for pid, total in refund_rows}
    return [payment_out(p, refunded=refunds.get(p.id)) for p in rows]


def member_reports(db: Session, member_id: uuid.UUID) -> list[ProblemReport]:
    _member_or_404(db, member_id)
    return list(db.scalars(select(ProblemReport).where(ProblemReport.member_user_id == member_id).order_by(ProblemReport.created_at.desc())).all())


def update_member(db: Session, owner: User, member_id: uuid.UUID, *, status: str | None, notes: str | None, request_id: str | None = None, ip: str | None = None) -> User:
    member = _member_or_404(db, member_id)
    if member.status == "ANONYMIZED":
        raise conflict("MEMBER_ANONYMIZED", "This member record was anonymized and cannot be edited.")
    before = {"status": member.status}
    if status is not None:
        new_status = status.upper()
        if new_status not in ("ACTIVE", "SUSPENDED"):
            raise unprocessable("INVALID_STATUS", "Member status must be ACTIVE or SUSPENDED.")
        if new_status != member.status:
            member.status = new_status
            member.updated_at = utcnow()
            if new_status == "SUSPENDED":
                for s in db.scalars(select(AuthSession).where(AuthSession.user_id == member.id, AuthSession.revoked_at.is_(None))).all():
                    s.revoked_at = utcnow()
    if notes is not None:
        profile = db.get(MemberProfile, member.id)
        if profile is None:
            profile = MemberProfile(user_id=member.id)
            db.add(profile)
        profile.notes = notes.strip() or None
        profile.updated_at = utcnow()
    write_audit(db, owner, "member.updated", entity_type="user", entity_id=member.id, before=before, after={"status": member.status, "notes_changed": notes is not None}, request_id=request_id, ip=ip)
    db.flush()
    return member


def _username_taken(db: Session, username: str, *, exclude_user_id: uuid.UUID | None = None) -> bool:
    stmt = select(User.id).where(User.username == username)
    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)
    return db.scalar(stmt.limit(1)) is not None


def _email_taken(db: Session, email: str, *, exclude_user_id: uuid.UUID | None = None) -> bool:
    user_stmt = select(User.id).where(func.lower(User.email) == email)
    profile_stmt = select(MemberProfile.user_id).where(func.lower(MemberProfile.email) == email)
    if exclude_user_id is not None:
        user_stmt = user_stmt.where(User.id != exclude_user_id)
        profile_stmt = profile_stmt.where(MemberProfile.user_id != exclude_user_id)
    return db.scalar(user_stmt.limit(1)) is not None or db.scalar(profile_stmt.limit(1)) is not None


def _unique_username_from_base(
    db: Session, base: str, *, exclude_user_id: uuid.UUID | None = None
) -> str:
    if not _username_taken(db, base, exclude_user_id=exclude_user_id):
        return base
    for suffix in range(2, 10_000):
        tail = f"-{suffix}"
        candidate = f"{base[:64 - len(tail)]}{tail}"
        if not _username_taken(db, candidate, exclude_user_id=exclude_user_id):
            return candidate
    raise conflict("USERNAME_TAKEN", "Could not derive a unique username. Provide one explicitly.")


def _username_base(raw: str) -> str:
    base = re.sub(r"[^a-z0-9._-]+", "-", (raw or "").strip().lower()).strip("-._")
    return base[:64].strip("-._")


def _unique_username_from_name(db: Session, full_name: str, *, exclude_user_id: uuid.UUID | None = None) -> str:
    base = _username_base(full_name)
    if len(base) < 3:
        base = "member"
    return _unique_username_from_base(db, base, exclude_user_id=exclude_user_id)


def _resolve_new_member_username(db: Session, *, full_name: str, email: str | None, explicit: str | None) -> str:
    if explicit is not None and explicit.strip():
        try:
            username = normalize_username(explicit)
        except ValueError as exc:
            raise unprocessable("INVALID_USERNAME", str(exc)) from exc
        if _username_taken(db, username):
            raise conflict("USERNAME_TAKEN", "That username is already taken.")
        return username
    if email:
        # Email handle (before @), normalised to the documented username alphabet.
        local = _username_base(email.split("@", 1)[0])
        if len(local) >= 3:
            return _unique_username_from_base(db, local)
    return _unique_username_from_name(db, full_name)


def create_member(
    db: Session,
    owner: User,
    *,
    full_name: str,
    phone: str,
    email: str | None = None,
    username: str | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> tuple[User, str, str]:
    full_name = (full_name or "").strip()
    if len(full_name) < 2 or len(full_name) > 120:
        raise unprocessable("INVALID_NAME", "Full name must be 2–120 characters.")
    try:
        normalized_phone = normalize_phone(phone)
    except ValueError as exc:
        raise unprocessable("INVALID_PHONE", str(exc)) from exc
    normalized_email: str | None = None
    if email is not None and email.strip():
        try:
            normalized_email = validate_email(email)
        except ValueError as exc:
            raise unprocessable("INVALID_EMAIL", str(exc)) from exc
    if db.scalar(select(User.id).where(User.phone == normalized_phone)) is not None:
        raise conflict("PHONE_TAKEN", "A member with this phone number already exists.")
    if normalized_email and _email_taken(db, normalized_email):
        raise conflict("EMAIL_TAKEN", "A member with this email already exists.")
    chosen_username = _resolve_new_member_username(db, full_name=full_name, email=normalized_email, explicit=username)
    initial_password = new_temporary_password(16)
    now = utcnow()
    member = User(
        role="MEMBER",
        status="ACTIVE",
        full_name=full_name,
        phone=normalized_phone,
        username=chosen_username,
        password_hash=hash_password(initial_password),
        must_change_password=True,
        password_changed_at=None,
        created_at=now,
        updated_at=now,
    )
    db.add(member)
    db.flush()
    db.add(MemberProfile(user_id=member.id, email=normalized_email))
    db.flush()
    write_audit(
        db,
        owner,
        "owner.member_created",
        entity_type="user",
        entity_id=member.id,
        after={
            "full_name": full_name,
            "phone": normalized_phone,
            "email": normalized_email,
            "username": chosen_username,
            "must_change_password": True,
        },
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return member, chosen_username, initial_password


def reset_member_credentials(
    db: Session,
    owner: User,
    member_id: uuid.UUID,
    *,
    username: str | None = None,
    new_password: str | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> tuple[str, str]:
    member = _member_or_404(db, member_id)
    if member.status == "ANONYMIZED":
        raise conflict("MEMBER_ANONYMIZED", "This member record was anonymized and cannot be edited.")
    before = {"username": member.username}
    chosen = member.username
    if username is not None and username.strip():
        try:
            candidate = normalize_username(username)
        except ValueError as exc:
            raise unprocessable("INVALID_USERNAME", str(exc)) from exc
        if _username_taken(db, candidate, exclude_user_id=member.id):
            raise conflict("USERNAME_TAKEN", "That username is already taken.")
        chosen = candidate
    if not chosen:
        chosen = _unique_username_from_name(db, member.full_name, exclude_user_id=member.id)
    if new_password is not None and new_password.strip():
        pw = new_password.strip()
        if len(pw) < 12 or len(pw) > 128:
            raise unprocessable("WEAK_PASSWORD", "Password must be 12-128 characters long.")
        next_password = pw
        password_source = "owner_custom"
    else:
        next_password = new_temporary_password(16)
        password_source = "generated_temporary"
    now = utcnow()
    member.username = chosen
    member.password_hash = hash_password(next_password)
    member.must_change_password = True
    member.password_changed_at = None
    member.updated_at = now
    revoked = revoke_all_sessions(db, member.id, audience="MEMBER")
    write_audit(
        db,
        owner,
        "owner.member_credentials_reset",
        entity_type="user",
        entity_id=member.id,
        before=before,
        after={"username": chosen, "password_source": password_source, "sessions_revoked": revoked},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return chosen, next_password


def revoke_member_sessions(
    db: Session,
    owner: User,
    member_id: uuid.UUID,
    *,
    request_id: str | None = None,
    ip: str | None = None,
) -> int:
    member = _member_or_404(db, member_id)
    revoked = revoke_all_sessions(db, member.id, audience="MEMBER")
    write_audit(
        db,
        owner,
        "owner.member_sessions_revoked",
        entity_type="user",
        entity_id=member.id,
        after={"revoked": revoked},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return revoked


def send_member_notification(db: Session, owner: User, member_id: uuid.UUID, *, title: str, body: str, request_id: str | None = None, ip: str | None = None) -> Any:
    member = _member_or_404(db, member_id)
    title = (title or "").strip()
    body = (body or "").strip()
    if len(title) < 3 or len(title) > 140:
        raise unprocessable("INVALID_TITLE", "Title must be 3–140 characters.")
    if len(body) < 3 or len(body) > 1000:
        raise unprocessable("INVALID_BODY", "Message must be 3–1000 characters.")
    n = notify(db, member.id, "OWNER_MESSAGE", title, body, "/notifications")
    write_audit(db, owner, "member.notification_sent", entity_type="user", entity_id=member.id, after={"title": title}, request_id=request_id, ip=ip)
    db.flush()
    return n


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------


def plan_payload(p: Plan) -> dict[str, Any]:
    return {"id": str(p.id), "code": p.code, "name": p.name, "price": f"{p.price:.2f}", "duration_days": p.duration_days, "active": p.active, "sort_order": p.sort_order, "created_at": p.created_at.isoformat().replace("+00:00", "Z") if p.created_at else None}


def list_plans(db: Session) -> list[Plan]:
    return list(db.scalars(select(Plan).order_by(Plan.sort_order, Plan.price)).all())


def create_plan(db: Session, owner: User, *, code: str, name: str, price: Decimal, duration_days: int, active: bool = True, request_id: str | None = None, ip: str | None = None) -> Plan:
    code = (code or "").strip().upper()
    name = (name or "").strip()
    if not re.fullmatch(r"[A-Z0-9_]{2,32}", code):
        raise unprocessable("INVALID_CODE", "Plan code must be 2–32 uppercase letters, digits or underscore.")
    if len(name) < 2 or len(name) > 80:
        raise unprocessable("INVALID_NAME", "Plan name must be 2–80 characters.")
    if Decimal(price) < 0 or Decimal(price) > Decimal("1000000"):
        raise unprocessable("INVALID_PRICE", "Price is out of range.")
    if duration_days < 1 or duration_days > 3660:
        raise unprocessable("INVALID_DURATION", "Duration must be between 1 and 3660 days.")
    if db.scalar(select(Plan.id).where(Plan.code == code)) is not None:
        raise conflict("PLAN_EXISTS", "A plan with this code already exists.")
    max_order = db.scalar(select(func.coalesce(func.max(Plan.sort_order), 0))) or 0
    p = Plan(code=code, name=name, price=Decimal(price), duration_days=duration_days, active=active, sort_order=int(max_order) + 1)
    db.add(p)
    db.flush()
    write_audit(db, owner, "plan.created", entity_type="plan", entity_id=p.id, after={"code": code, "name": name, "price": f"{p.price:.2f}", "duration_days": duration_days}, request_id=request_id, ip=ip)
    cache.invalidate_plans()
    return p


def update_plan(db: Session, owner: User, plan_id: uuid.UUID, data: dict[str, Any], request_id: str | None = None, ip: str | None = None) -> Plan:
    p = db.get(Plan, plan_id)
    if p is None:
        raise not_found("Plan not found.")
    before = {"name": p.name, "price": f"{p.price:.2f}", "duration_days": p.duration_days, "active": p.active}
    if data.get("name") is not None:
        name = data["name"].strip()
        if len(name) < 2 or len(name) > 80:
            raise unprocessable("INVALID_NAME", "Plan name must be 2–80 characters.")
        p.name = name
    if data.get("price") is not None:
        price = Decimal(str(data["price"]))
        if price < 0 or price > Decimal("1000000"):
            raise unprocessable("INVALID_PRICE", "Price is out of range.")
        p.price = price
    if data.get("duration_days") is not None:
        d = int(data["duration_days"])
        if d < 1 or d > 3660:
            raise unprocessable("INVALID_DURATION", "Duration must be between 1 and 3660 days.")
        p.duration_days = d
    if data.get("active") is not None:
        p.active = bool(data["active"])
    p.updated_at = utcnow()
    write_audit(db, owner, "plan.updated", entity_type="plan", entity_id=p.id, before=before, after={"name": p.name, "price": f"{p.price:.2f}", "duration_days": p.duration_days, "active": p.active}, request_id=request_id, ip=ip)
    db.flush()
    cache.invalidate_plans()
    return p


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------


def list_payments(
    db: Session,
    *,
    status: str | None = None,
    method: str | None = None,
    provider: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    query: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    from ..timeutil import ist_day_bounds_utc

    stmt = select(Payment, User).join(User, User.id == Payment.member_user_id)
    count_stmt = select(func.count()).select_from(Payment).join(User, User.id == Payment.member_user_id)
    filters = []
    if status:
        filters.append(Payment.status == status.upper())
    if method:
        filters.append(Payment.method == method.upper())
    if provider:
        filters.append(Payment.provider == provider.upper())
    if date_from:
        filters.append(Payment.created_at >= ist_day_bounds_utc(date_from)[0])
    if date_to:
        filters.append(Payment.created_at < ist_day_bounds_utc(date_to)[1])
    if query:
        q = f"%{query.strip()}%"
        filters.append(or_(User.full_name.ilike(q), User.phone.ilike(q), Payment.provider_order_id.ilike(q), Payment.provider_payment_id.ilike(q), Payment.plan_name.ilike(q)))
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(Payment.created_at.desc()).offset(offset).limit(limit)).all()
    ids = [p.id for p, _ in rows]
    refunds: dict[uuid.UUID, Decimal] = {}
    if ids:
        refunds = {
            pid: Decimal(total_)
            for pid, total_ in db.execute(
                select(Refund.payment_id, func.coalesce(func.sum(Refund.amount), 0)).where(Refund.payment_id.in_(ids), Refund.status.in_(("REQUESTED", "PROCESSING", "PROCESSED"))).group_by(Refund.payment_id)
            ).all()
        }
    data = []
    for p, u in rows:
        out = payment_out(p, refunded=refunds.get(p.id))
        out["member"] = {"id": str(u.id), "full_name": u.full_name, "phone": u.phone}
        data.append(out)
    return {"data": data, "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}


def payment_detail(db: Session, payment: Payment) -> dict[str, Any]:
    member = db.get(User, payment.member_user_id)
    refunds = list(db.scalars(select(Refund).where(Refund.payment_id == payment.id).order_by(Refund.created_at.desc())).all())
    out = billing.payment_payload(db, payment)
    out["member"] = {"id": str(member.id), "full_name": member.full_name, "phone": member.phone, "email": member.email} if member else None
    if payment.membership_id:
        m = db.get(Membership, payment.membership_id)
        out["membership"] = membership_out(m) if m else None
    out["refunds"] = [refund_out(r) for r in refunds]
    events = []
    if payment.provider_order_id:
        rows = db.scalars(
            select(PaymentWebhookEvent)
            .where(cast(PaymentWebhookEvent.payload, Text).ilike(f"%{payment.provider_order_id}%"))
            .order_by(PaymentWebhookEvent.received_at.desc())
            .limit(20)
        ).all()
        events = [
            {"id": str(e.id), "event_id": e.event_id, "event_type": e.event_type, "status": e.status, "received_at": e.received_at.isoformat().replace("+00:00", "Z") if e.received_at else None, "processed_at": e.processed_at.isoformat().replace("+00:00", "Z") if e.processed_at else None}
            for e in rows
        ]
    out["webhook_events"] = events
    return out


# ---------------------------------------------------------------------------
# Audit logs, settings
# ---------------------------------------------------------------------------


def list_audit_logs(
    db: Session,
    owner: User,
    *,
    actor_id: uuid.UUID | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    from ..timeutil import ist_day_bounds_utc

    stmt = select(AuditLog)
    count_stmt = select(func.count()).select_from(AuditLog)
    filters = []
    if actor_id:
        filters.append(AuditLog.actor_user_id == actor_id)
    if action:
        filters.append(AuditLog.action.ilike(f"%{action.strip()}%"))
    if entity_type:
        filters.append(AuditLog.entity_type == entity_type)
    if entity_id:
        filters.append(AuditLog.entity_id == entity_id)
    if date_from:
        filters.append(AuditLog.created_at >= ist_day_bounds_utc(date_from)[0])
    if date_to:
        filters.append(AuditLog.created_at < ist_day_bounds_utc(date_to)[1])
    if owner.role != "SUPER_ADMIN":
        filters.append(~AuditLog.action.like("settings.%"))
        filters.append(~AuditLog.action.like("owner_user.%"))
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)).all()
    return {"data": [audit_out(a) for a in rows], "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}


def settings_payload(db: Session) -> dict[str, Any]:
    s = get_settings()
    values = get_all_settings(db)
    safe = {k: values.get(k) for k in sorted(ALLOWED_SETTINGS)}
    return {
        "settings": safe,
        "allowlisted_keys": sorted(ALLOWED_SETTINGS),
        "config": {
            "app_env": s.app_env,
            "timezone": s.default_timezone,
            "currency": s.currency,
            "member_app_url": s.member_app_url,
            "owner_app_url": s.owner_app_url,
            "sms_provider": s.sms_provider,
            "sms_simulated": s.sms_provider in ("dev", ""),
            "payment_provider": "RAZORPAY" if (s.razorpay_key_id and s.razorpay_key_secret and not s.is_test) else "SIMULATOR",
            "push_adapter": "fcm" if s.fcm_project_id and s.fcm_service_account_file else "development (no external delivery)",
            "whatsapp_adapter": "meta" if (s.whatsapp_access_token and s.whatsapp_phone_number_id and not s.is_test) else "development (no external delivery)",
            "storage_adapter": "local filesystem",
        },
    }


def update_settings(db: Session, owner: User, updates: list[dict[str, Any]], request_id: str | None = None, ip: str | None = None) -> dict[str, Any]:
    results = []
    for item in updates:
        key = str(item.get("key") or "")
        if key not in ALLOWED_SETTINGS:
            raise unprocessable("SETTING_NOT_ALLOWED", f"Setting '{key}' cannot be changed here.")
        typ, lo, hi = ALLOWED_SETTINGS[key]
        value = item.get("value")
        if typ is bool:
            if not isinstance(value, bool):
                raise unprocessable("INVALID_SETTING_VALUE", f"{key} must be true or false.")
            coerced: Any = value
        elif typ is int:
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise unprocessable("INVALID_SETTING_VALUE", f"{key} must be a whole number.")
            try:
                coerced = int(value)
            except Exception as exc:
                raise unprocessable("INVALID_SETTING_VALUE", f"{key} must be a whole number.") from exc
            if (lo is not None and coerced < lo) or (hi is not None and coerced > hi):
                raise unprocessable("INVALID_SETTING_VALUE", f"{key} must be between {lo} and {hi}.")
        else:
            coerced = value
        old = get_setting(db, key)
        row = db.get(SystemSetting, key)
        if row is None:
            row = SystemSetting(key=key, value={"value": coerced}, updated_by=owner.id)
            db.add(row)
        else:
            row.value = {"value": coerced}
            row.updated_by = owner.id
            row.updated_at = utcnow()
        write_audit(db, owner, "settings.updated", entity_type="system_setting", entity_id=key, before={key: old}, after={key: coerced}, request_id=request_id, ip=ip)
        results.append({"key": key, "value": coerced})
    db.flush()
    return {"updated": results, "settings": {k: get_setting(db, k) for k in sorted(ALLOWED_SETTINGS)}}


# ---------------------------------------------------------------------------
# Owner accounts (super admin)
# ---------------------------------------------------------------------------


def owner_user_payload(u: User) -> dict[str, Any]:
    out = user_public(u)
    out["status"] = u.status
    out["totp_enrolled"] = u.totp_enrolled_at is not None and u.totp_secret_enc is not None
    return out


def _password_policy(password: str) -> None:
    if not isinstance(password, str) or len(password) < 10:
        raise unprocessable("WEAK_PASSWORD", "Password must be at least 10 characters.")
    classes = sum([any(c.islower() for c in password), any(c.isupper() for c in password), any(c.isdigit() for c in password), any(not c.isalnum() for c in password)])
    if classes < 3:
        raise unprocessable("WEAK_PASSWORD", "Use at least three of: lowercase, uppercase, numbers, symbols.")


def list_owner_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).where(User.role.in_(("OWNER", "SUPER_ADMIN"))).order_by(User.created_at)).all())


def create_owner_user(db: Session, actor: User, *, full_name: str, email: str, role: str, password: str, phone: str | None = None, request_id: str | None = None, ip: str | None = None) -> User:
    full_name = (full_name or "").strip()
    if len(full_name) < 2 or len(full_name) > 120:
        raise unprocessable("INVALID_NAME", "Full name must be 2–120 characters.")
    try:
        email = validate_email(email)
    except ValueError as exc:
        raise unprocessable("INVALID_EMAIL", str(exc)) from exc
    role = (role or "").upper()
    if role not in ("OWNER", "SUPER_ADMIN"):
        raise unprocessable("INVALID_ROLE", "Role must be OWNER or SUPER_ADMIN.")
    _password_policy(password)
    phone = (phone or "").strip() or None
    if phone and len(phone) > 20:
        raise unprocessable("INVALID_PHONE", "Phone is too long.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise conflict("EMAIL_EXISTS", "An account with this email already exists.")
    if phone and db.scalar(select(User.id).where(User.phone == phone)) is not None:
        raise conflict("PHONE_EXISTS", "An account with this phone already exists.")
    u = User(role=role, status="ACTIVE", full_name=full_name, email=email, phone=phone, password_hash=hash_password(password))
    db.add(u)
    db.flush()
    write_audit(db, actor, "owner_user.created", entity_type="user", entity_id=u.id, after={"email": email, "role": role}, request_id=request_id, ip=ip)
    return u


def update_owner_user(db: Session, actor: User, user_id: uuid.UUID, *, full_name: str | None, role: str | None, status: str | None, request_id: str | None = None, ip: str | None = None) -> User:
    u = db.get(User, user_id)
    if u is None or u.role not in ("OWNER", "SUPER_ADMIN"):
        raise not_found("Owner account not found.")
    if u.id == actor.id and ((role and role.upper() != u.role) or (status and status.upper() != u.status)):
        raise conflict("SELF_CHANGE_FORBIDDEN", "You cannot demote or deactivate your own account.")
    before = {"full_name": u.full_name, "role": u.role, "status": u.status}
    if full_name is not None:
        if len(full_name.strip()) < 2:
            raise unprocessable("INVALID_NAME", "Full name must be at least 2 characters.")
        u.full_name = full_name.strip()[:120]
    if role is not None:
        r = role.upper()
        if r not in ("OWNER", "SUPER_ADMIN"):
            raise unprocessable("INVALID_ROLE", "Role must be OWNER or SUPER_ADMIN.")
        u.role = r
    if status is not None:
        st = status.upper()
        if st not in ("ACTIVE", "SUSPENDED"):
            raise unprocessable("INVALID_STATUS", "Status must be ACTIVE or SUSPENDED.")
        u.status = st
        if st == "SUSPENDED":
            for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))).all():
                s.revoked_at = utcnow()
    u.updated_at = utcnow()
    write_audit(db, actor, "owner_user.updated", entity_type="user", entity_id=u.id, before=before, after={"full_name": u.full_name, "role": u.role, "status": u.status}, request_id=request_id, ip=ip)
    db.flush()
    return u


def reset_owner_password(db: Session, actor: User, user_id: uuid.UUID, new_password: str, request_id: str | None = None, ip: str | None = None) -> None:
    from ..security import hash_password as hp

    u = db.get(User, user_id)
    if u is None or u.role not in ("OWNER", "SUPER_ADMIN"):
        raise not_found("Owner account not found.")
    _password_policy(new_password)
    u.password_hash = hp(new_password)
    u.updated_at = utcnow()
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))).all():
        s.revoked_at = utcnow()
    write_audit(db, actor, "owner_user.password_reset", entity_type="user", entity_id=u.id, after={"sessions_revoked": True}, request_id=request_id, ip=ip)
    db.flush()


# ---------------------------------------------------------------------------
# Data requests + anonymisation
# ---------------------------------------------------------------------------


def anonymize_member(db: Session, owner: User, member: User, request_id: str | None = None, ip: str | None = None) -> None:
    profile = db.get(MemberProfile, member.id)
    now = utcnow()
    member.full_name = "Deleted member"
    member.phone = None
    member.email = None
    member.password_hash = None
    member.totp_secret_enc = None
    member.status = "ANONYMIZED"
    member.updated_at = now
    if profile is not None:
        profile.email = None
        profile.date_of_birth = None
        profile.gender = None
        profile.address = None
        profile.city = None
        profile.emergency_contact = None
        profile.notes = None
        profile.leaderboard_opt_in = False
        profile.leaderboard_name = None
        profile.progress_sharing = "PRIVATE"
        profile.push_opt_in = False
        profile.whatsapp_opt_in = False
        profile.sms_opt_in = False
        profile.email_opt_in = False
        profile.updated_at = now
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == member.id, AuthSession.revoked_at.is_(None))).all():
        s.revoked_at = now
    for d in db.scalars(select(NotificationDevice).where(NotificationDevice.user_id == member.id, NotificationDevice.revoked_at.is_(None))).all():
        d.revoked_at = now
    write_audit(db, owner, "member.anonymized", entity_type="user", entity_id=member.id, after={"retention": "Financial/payment and attendance records retained without profile PII"}, request_id=request_id, ip=ip)


def list_data_requests(db: Session, *, status: str | None = None, limit: int = 25, offset: int = 0) -> dict[str, Any]:
    stmt = select(DataRequest, User).join(User, User.id == DataRequest.member_user_id)
    count_stmt = select(func.count()).select_from(DataRequest)
    if status:
        stmt = stmt.where(DataRequest.status == status.upper())
        count_stmt = count_stmt.where(DataRequest.status == status.upper())
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(DataRequest.created_at.desc()).offset(offset).limit(limit)).all()
    data = []
    for r, u in rows:
        d = data_request_out(r)
        d["member"] = {"id": str(u.id), "full_name": u.full_name, "phone": u.phone}
        data.append(d)
    return {"data": data, "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}


def update_data_request(db: Session, owner: User, request_id_: uuid.UUID, *, status: str, resolution_notes: str, request_id: str | None = None, ip: str | None = None) -> DataRequest:
    r = db.get(DataRequest, request_id_)
    if r is None:
        raise not_found("Data request not found.")
    status = (status or "").upper()
    if status not in ("IN_PROGRESS", "COMPLETED", "REJECTED"):
        raise unprocessable("INVALID_STATUS", "Status must be IN_PROGRESS, COMPLETED or REJECTED.")
    if len((resolution_notes or "").strip()) < 3:
        raise unprocessable("NOTES_REQUIRED", "Resolution notes are required.")
    before = {"status": r.status}
    r.status = status
    r.resolution_notes = resolution_notes.strip()[:2000]
    r.updated_at = utcnow()
    member = db.get(User, r.member_user_id)
    if status == "COMPLETED":
        if member is not None and r.type == "ERASURE":
            anonymize_member(db, owner, member, request_id=request_id, ip=ip)
        elif member is not None:
            notify(db, member.id, "DATA_REQUEST_COMPLETED", "Your data request is complete", r.resolution_notes or "Your request has been completed.", "/profile")
    write_audit(db, owner, "data_request.updated", entity_type="data_request", entity_id=r.id, before=before, after={"status": status, "type": r.type}, request_id=request_id, ip=ip)
    db.flush()
    return r
