"""Additional member endpoints: attendance range/streak, notification preferences, session list."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from rg_db.models import Attendance, MemberProfile
from rg_db.models import Session as AuthSession
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import write_audit
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member
from ..errors import unprocessable
from ..serializers import attendance_out, dt
from ..services import attendance as att
from ..timeutil import ist_today, utcnow

router = APIRouter(tags=["member-extra"])


def _profile(db: Session, user_id: uuid.UUID) -> MemberProfile:
    p = db.get(MemberProfile, user_id)
    if p is None:
        p = MemberProfile(user_id=user_id)
        db.add(p)
        db.flush()
    return p


# ---------------------------------------------------------------------------
# Attendance range + streak
# ---------------------------------------------------------------------------


@router.get("/me/attendance")
def my_attendance_range(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    today = ist_today()
    end = date_to or today
    start = date_from or (end.replace(day=1))
    if start > end:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (end - start).days > 366:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 366 days.")
    rows = db.scalars(
        select(Attendance)
        .where(Attendance.member_user_id == ctx.user.id, Attendance.business_date >= start, Attendance.business_date <= end)
        .order_by(Attendance.business_date.desc())
    ).all()
    counts = {"VERIFIED": 0, "SELF_REPORTED": 0, "PENDING": 0, "REJECTED": 0}
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "data": [attendance_out(r) for r in rows],
        "counts": counts,
        "note": "Self-reported entries are never counted as verified attendance.",
    }


@router.get("/me/attendance/streak")
def my_streak(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    stats = att.streak_stats(db, ctx.user.id)
    return {k: v for k, v in stats.items() if k != "verified_dates"} | {"note": "Streaks count VERIFIED gym visits only."}


# ---------------------------------------------------------------------------
# Notification preferences
# ---------------------------------------------------------------------------


def _prefs_out(p: MemberProfile) -> dict[str, Any]:
    return {
        "push_enabled": p.push_opt_in,
        "whatsapp_enabled": p.whatsapp_opt_in,
        "sms_enabled": p.sms_opt_in,
        "email_enabled": p.email_opt_in,
        "quiet_hours_start": p.quiet_hours_start,
        "quiet_hours_end": p.quiet_hours_end,
        "language": p.language,
        "whatsapp_consent": {
            "granted": bool(p.whatsapp_opt_in),
            "recorded_at": dt(p.whatsapp_opted_in_at),
            "note": "WhatsApp messages are only sent by configured providers when you opt in.",
        },
        "push_opt_in": p.push_opt_in,
        "whatsapp_opt_in": p.whatsapp_opt_in,
        "sms_opt_in": p.sms_opt_in,
        "email_opt_in": p.email_opt_in,
    }


@router.get("/me/notification-preferences")
def get_notification_preferences(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return _prefs_out(_profile(db, ctx.user.id))


class NotificationPrefsBody(BaseModel):
    push_enabled: bool | None = None
    whatsapp_enabled: bool | None = None
    sms_enabled: bool | None = None
    email_enabled: bool | None = None
    push_opt_in: bool | None = None
    whatsapp_opt_in: bool | None = None
    sms_opt_in: bool | None = None
    email_opt_in: bool | None = None
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    language: str | None = Field(default=None, max_length=8)


@router.patch("/me/notification-preferences")
def patch_notification_preferences(body: NotificationPrefsBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    fields = body.model_fields_set
    p = _profile(db, ctx.user.id)
    before = _prefs_out(p)
    push = body.push_enabled if body.push_enabled is not None else body.push_opt_in
    wa = body.whatsapp_enabled if body.whatsapp_enabled is not None else body.whatsapp_opt_in
    sms = body.sms_enabled if body.sms_enabled is not None else body.sms_opt_in
    email = body.email_enabled if body.email_enabled is not None else body.email_opt_in
    if push is not None:
        p.push_opt_in = push
    if sms is not None:
        p.sms_opt_in = sms
    if email is not None:
        p.email_opt_in = email
    if wa is not None:
        if wa and not p.whatsapp_opt_in:
            p.whatsapp_opted_in_at = utcnow()
            p.whatsapp_opt_in = True
        elif not wa:
            p.whatsapp_opt_in = False
            p.whatsapp_opted_in_at = None
    if "quiet_hours_start" in fields:
        p.quiet_hours_start = body.quiet_hours_start
    if "quiet_hours_end" in fields:
        p.quiet_hours_end = body.quiet_hours_end
    if body.language is not None:
        lang = body.language.upper()
        if lang not in ("EN", "HI", "MR", "HINGLISH"):
            raise unprocessable("INVALID_LANGUAGE", "Language must be EN, HI, MR or HINGLISH.")
        p.language = lang
    p.updated_at = utcnow()
    after = _prefs_out(p)
    write_audit(
        db,
        ctx.user,
        "member.notification_preferences_updated",
        entity_type="user",
        entity_id=ctx.user.id,
        before={k: before[k] for k in ("push_enabled", "whatsapp_enabled", "sms_enabled", "email_enabled", "quiet_hours_start", "quiet_hours_end", "language")},
        after={k: after[k] for k in ("push_enabled", "whatsapp_enabled", "sms_enabled", "email_enabled", "quiet_hours_start", "quiet_hours_end", "language")},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return after


# ---------------------------------------------------------------------------
# Member session listing (aliases under /auth/member/sessions)
# ---------------------------------------------------------------------------


def _session_out(s: AuthSession, current_id: uuid.UUID) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "ip": s.ip,
        "user_agent": s.user_agent,
        "created_at": dt(s.created_at),
        "last_seen_at": dt(s.last_seen_at),
        "expires_at": dt(s.expires_at),
        "current": s.id == current_id,
    }


@router.get("/auth/member/sessions")
def my_sessions(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    now = utcnow()
    rows = db.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == ctx.user.id, AuthSession.audience == "MEMBER", AuthSession.revoked_at.is_(None), AuthSession.expires_at > now)
        .order_by(AuthSession.last_seen_at.desc())
    ).all()
    ids = {s.id for s in rows}
    if ctx.session.id not in ids:
        rows = [ctx.session, *rows]
    return {"data": [_session_out(s, ctx.session.id) for s in rows]}


@router.delete("/auth/member/sessions/{session_id}", status_code=204)
def revoke_my_session(session_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> None:
    from fastapi import Response

    s = db.get(AuthSession, session_id)
    if s is None or s.user_id != ctx.user.id or s.audience != "MEMBER":
        from ..errors import not_found

        raise not_found("Session not found.")
    if s.id == ctx.session.id:
        raise unprocessable("CANNOT_REVOKE_CURRENT", "Use logout to end the current session.")
    if s.revoked_at is None:
        s.revoked_at = utcnow()
        write_audit(db, ctx.user, "auth.session_revoked", entity_type="session", entity_id=s.id, request_id=request_id(request), ip=client_ip(request))
    return Response(status_code=204)
