"""Attendance endpoints: member check-in/self-report and owner QR console/management."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import Attendance, AttendanceDispute, QrToken, User
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..common import write_audit
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member, require_owner
from ..errors import not_found, unprocessable
from ..serializers import attendance_out, dt
from ..services import attendance as att
from ..timeutil import ist_today, utcnow

router = APIRouter(tags=["attendance"])


# ---------------------------------------------------------------------------
# Member
# ---------------------------------------------------------------------------


def _today_payload(db: Session, user: User) -> dict[str, Any]:
    state = att.today_state(db, user)
    prompt = state["prompt"]
    attendance = state["attendance"]
    return {
        "today": state["today"].isoformat(),
        "server_time": dt(state["now"]),
        "attendance": attendance_out(attendance) if attendance else None,
        "eligible": state["eligible"],
        "membership_status": state["membership_status"],
        "prompt": {"id": str(prompt.id), "business_date": prompt.business_date.isoformat(), "response": prompt.response, "question": "Did you visit the gym today?"} if prompt else None,
        "stats": {k: v for k, v in state["stats"].items() if k != "verified_dates"},
    }


@router.get("/me/attendance/today")
def my_today(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return _today_payload(db, ctx.user)


@router.get("/me/attendance/calendar")
def my_calendar(
    year: int | None = Query(default=None, ge=2020, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    today = ist_today()
    year = year or today.year
    month = month or today.month
    days = att.month_calendar(db, ctx.user.id, year, month)
    stats = att.streak_stats(db, ctx.user.id, today)
    return {"year": year, "month": month, "days": days, "stats": {k: v for k, v in stats.items() if k != "verified_dates"}}


@router.get("/me/attendance/recent")
def my_recent(limit: int = Query(default=20, ge=1, le=60), ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = db.scalars(select(Attendance).where(Attendance.member_user_id == ctx.user.id).order_by(Attendance.business_date.desc()).limit(limit)).all()
    return {"data": [attendance_out(a) for a in rows]}


class CheckinBody(BaseModel):
    code: str = Field(min_length=4, max_length=200)


@router.post("/me/attendance/qr-checkin")
def qr_checkin(body: CheckinBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    ratelimit.rate_limit(f"checkin:{ctx.user.id}", 12, 60)
    ratelimit.rate_limit(f"checkin-ip:{client_ip(request)}", 60, 60)
    result = att.checkin_with_code(db, ctx.user, body.code, request_id=request_id(request), ip=client_ip(request))
    stats = att.streak_stats(db, ctx.user.id)
    return {
        "attendance": attendance_out(result["attendance"]),
        "upgraded": result["upgraded"],
        "first_checkin": result["first_checkin"],
        "stats": {k: v for k, v in stats.items() if k != "verified_dates"},
    }


class SelfReportBody(BaseModel):
    prompt_id: uuid.UUID
    response: Literal["YES", "NO"]


@router.post("/me/attendance/self-report")
def self_report(body: SelfReportBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = att.submit_self_report(db, ctx.user, prompt_id=body.prompt_id, response=body.response, request_id=request_id(request), ip=client_ip(request))
    return {
        "prompt": {"id": str(result["prompt"].id), "response": result["prompt"].response, "business_date": result["prompt"].business_date.isoformat()},
        "attendance": attendance_out(result["attendance"]) if result["attendance"] else None,
        "idempotent": result["idempotent"],
        "notice": "Recorded as self-reported. It does not count as a verified gym visit." if result["prompt"].response == "YES" else "Thanks — nothing recorded for today.",
    }


class DisputeBody(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/me/attendance/{attendance_id}/dispute", status_code=201)
def dispute_attendance(attendance_id: uuid.UUID, body: DisputeBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = att.create_dispute(db, ctx.user, attendance_id, body.reason)
    write_audit(db, ctx.user, "attendance.dispute_created", entity_type="attendance_dispute", entity_id=d.id, reason=body.reason, request_id=request_id(request), ip=client_ip(request))
    return {"id": str(d.id), "attendance_id": str(d.attendance_id), "status": d.status, "reason": d.reason, "created_at": dt(d.created_at)}


# ---------------------------------------------------------------------------
# Owner
# ---------------------------------------------------------------------------


@router.post("/owner/qr-tokens", status_code=201)
def owner_generate_qr(request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = att.generate_qr_token(db, ctx.user)
    return out


@router.get("/owner/qr-tokens/active")
def owner_active_qr(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    now = utcnow()
    token = db.scalar(select(QrToken).where(QrToken.revoked_at.is_(None), QrToken.expires_at > now).order_by(QrToken.created_at.desc()).limit(1))
    return {"active": bool(token), "expires_at": dt(token.expires_at) if token else None, "server_time": dt(now)}


@router.get("/owner/attendance/today")
def owner_today(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    today = ist_today()
    rows = db.execute(
        select(Attendance, User).join(User, User.id == Attendance.member_user_id).where(Attendance.business_date == today).order_by(Attendance.checked_in_at.desc())
    ).all()
    counts = {"verified": 0, "self_reported": 0, "pending": 0, "rejected": 0}
    data = []
    for a, u in rows:
        if a.status == "VERIFIED":
            counts["verified"] += 1
        elif a.status == "SELF_REPORTED":
            counts["self_reported"] += 1
        elif a.status == "PENDING":
            counts["pending"] += 1
        else:
            counts["rejected"] += 1
        data.append(attendance_out(a, u))
    now = utcnow()
    token = db.scalar(select(QrToken).where(QrToken.revoked_at.is_(None), QrToken.expires_at > now).order_by(QrToken.created_at.desc()).limit(1))
    return {"date": today.isoformat(), "server_time": dt(now), "counts": counts, "data": data, "active_qr_expires_at": dt(token.expires_at) if token else None}


@router.get("/owner/attendance")
def owner_history(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    status: str | None = Query(default=None),
    method: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    today = ist_today()
    d_to = date_to or today
    d_from = date_from or (d_to - timedelta(days=29))
    if d_from > d_to:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (d_to - d_from).days > 366:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 366 days.")
    stmt = select(Attendance, User).join(User, User.id == Attendance.member_user_id).where(Attendance.business_date >= d_from, Attendance.business_date <= d_to)
    count_stmt = select(func.count()).select_from(Attendance).where(Attendance.business_date >= d_from, Attendance.business_date <= d_to)
    if status:
        stmt = stmt.where(Attendance.status == status.upper())
        count_stmt = count_stmt.where(Attendance.status == status.upper())
    if method:
        stmt = stmt.where(Attendance.method == method.upper())
        count_stmt = count_stmt.where(Attendance.method == method.upper())
    total = db.scalar(count_stmt) or 0
    rows = db.execute(stmt.order_by(Attendance.business_date.desc(), Attendance.checked_in_at.desc()).offset(offset).limit(limit)).all()
    return {"data": [attendance_out(a, u) for a, u in rows], "total": int(total), "from": d_from.isoformat(), "to": d_to.isoformat()}


class ManualAttendanceBody(BaseModel):
    member_user_id: uuid.UUID
    business_date: date | None = None
    note: str = Field(min_length=3, max_length=500)
    action: Literal["VERIFY", "REJECT"] = "VERIFY"


@router.post("/owner/attendance")
def owner_manual(body: ManualAttendanceBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = att.manual_mark(
        db,
        ctx.user,
        member_id=body.member_user_id,
        business_date=body.business_date,
        note=body.note,
        action=body.action,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return {"attendance": attendance_out(result["attendance"]), "upgraded": result["upgraded"]}


@router.get("/owner/attendance/disputes")
def owner_disputes(status: str = Query(default="OPEN"), ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    stmt = select(AttendanceDispute, Attendance, User).join(Attendance, Attendance.id == AttendanceDispute.attendance_id).join(User, User.id == AttendanceDispute.member_user_id)
    if status.upper() != "ALL":
        stmt = stmt.where(AttendanceDispute.status == status.upper())
    rows = db.execute(stmt.order_by(AttendanceDispute.created_at.desc())).all()
    return {
        "data": [
            {
                "id": str(d.id),
                "status": d.status,
                "reason": d.reason,
                "resolution_note": d.resolution_note,
                "created_at": dt(d.created_at),
                "resolved_at": dt(d.resolved_at),
                "member": {"id": str(u.id), "full_name": u.full_name, "phone": u.phone},
                "attendance": attendance_out(a),
            }
            for d, a, u in rows
        ]
    }


class DisputeResolveBody(BaseModel):
    status: Literal["RESOLVED", "REJECTED"]
    note: str = Field(min_length=3, max_length=500)


@router.post("/owner/attendance/disputes/{dispute_id}")
def owner_resolve_dispute(dispute_id: uuid.UUID, body: DisputeResolveBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = db.get(AttendanceDispute, dispute_id)
    if d is None:
        raise not_found("Dispute not found.")
    d = att.resolve_dispute(db, ctx.user, d, status=body.status, note=body.note, request_id=request_id(request), ip=client_ip(request))
    return {"id": str(d.id), "status": d.status, "resolution_note": d.resolution_note, "resolved_at": dt(d.resolved_at)}


# ---------------------------------------------------------------------------
# Owner: explicit verification, rejection, CSV export, dispute alias
# ---------------------------------------------------------------------------


class AttendanceNoteBody(BaseModel):
    note: str | None = Field(default=None, max_length=500)
    reason: str | None = Field(default=None, max_length=500)


def _mark_by_id(attendance_id: uuid.UUID, action: str, note: str | None, request: Request, ctx: AuthContext, db: Session) -> dict[str, Any]:
    row = db.get(Attendance, attendance_id)
    if row is None:
        raise not_found("Attendance record not found.")
    result = att.manual_mark(
        db,
        ctx.user,
        member_id=row.member_user_id,
        business_date=row.business_date,
        note=(note or "").strip(),
        action=action,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return {"attendance": attendance_out(result["attendance"]), "upgraded": result["upgraded"]}


@router.post("/owner/attendance/{attendance_id}/verify")
def owner_verify_attendance(attendance_id: uuid.UUID, body: AttendanceNoteBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return _mark_by_id(attendance_id, "VERIFY", body.note, request, ctx, db)


@router.post("/owner/attendance/{attendance_id}/reject")
def owner_reject_attendance(attendance_id: uuid.UUID, body: AttendanceNoteBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return _mark_by_id(attendance_id, "REJECT", body.reason or body.note, request, ctx, db)


@router.post("/owner/attendance/disputes/{dispute_id}/resolve")
def owner_resolve_dispute_alias(dispute_id: uuid.UUID, body: DisputeResolveBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return owner_resolve_dispute(dispute_id, DisputeResolveBody(status=body.status, note=body.note), request, ctx, db)


@router.get("/owner/attendance/export.csv")
def owner_export_attendance(
    request: Request,
    response: Response,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    import csv
    import io

    from rg_db.models import FileObject

    from .. import providers
    from ..config import get_settings
    from ..timeutil import ist_today

    today = ist_today()
    end = date_to or today
    start = date_from or end.replace(day=1)
    if start > end:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (end - start).days > 366:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 366 days.")
    rows = db.execute(
        select(Attendance, User)
        .join(User, User.id == Attendance.member_user_id)
        .where(Attendance.business_date >= start, Attendance.business_date <= end)
        .order_by(Attendance.business_date, Attendance.checked_in_at)
    ).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["business_date", "member_name", "phone", "status", "method", "checked_in_at_utc", "self_reported_note"])
    for a, u in rows:
        w.writerow([a.business_date.isoformat(), u.full_name, u.phone, a.status, a.method, dt(a.checked_in_at) or "", "Self-reported (not verified)" if a.status == "SELF_REPORTED" else ""])
    data = buf.getvalue().encode("utf-8")
    settings = get_settings()
    key = providers.new_storage_key("exports", f"attendance-{start.isoformat()}-to-{end.isoformat()}.csv")
    providers.storage_put(settings, settings.storage_private_bucket, key, data, "text/csv")
    f = FileObject(
        owner_user_id=ctx.user.id,
        purpose="EXPORT",
        bucket=settings.storage_private_bucket,
        object_key=key,
        original_name=f"attendance-{start.isoformat()}-to-{end.isoformat()}.csv",
        content_type="text/csv",
        size_bytes=len(data),
        status="READY",
        is_public=False,
    )
    db.add(f)
    db.flush()
    write_audit(db, ctx.user, "attendance.exported", entity_type="file", entity_id=f.id, after={"from": start.isoformat(), "to": end.isoformat(), "rows": len(rows)}, request_id=request_id(request), ip=client_ip(request))
    response.status_code = 202
    return {
        "export_id": str(f.id),
        "file_id": str(f.id),
        "rows": len(rows),
        "from": start.isoformat(),
        "to": end.isoformat(),
        "url": providers.sign_private_file(settings, str(f.id), str(ctx.user.id)),
        "expires_in": settings.storage_signed_url_ttl_seconds,
        "note": "Only VERIFIED rows count as verified attendance. SELF_REPORTED rows are labelled and never counted as verified.",
    }
