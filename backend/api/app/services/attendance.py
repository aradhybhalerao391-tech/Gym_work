"""Attendance domain service: QR tokens, verified check-in, self-reports, streaks, leaderboard."""

from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from rg_db.models import (
    Attendance,
    AttendanceDispute,
    MemberProfile,
    QrToken,
    SelfReportPrompt,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..common import get_setting, write_audit
from ..errors import AppError, conflict, not_found, unprocessable
from ..security import new_qr_token, sha256_hex
from ..timeutil import ist_today, to_ist, utcnow
from . import memberships as ms


def generate_qr_token(db: Session, owner: User) -> dict[str, Any]:
    now = utcnow()
    ttl = int(get_setting(db, "qr_ttl_seconds", 60))
    active = db.scalars(select(QrToken).where(QrToken.revoked_at.is_(None), QrToken.expires_at > now)).all()
    for old in active:
        old.revoked_at = now
    raw_token, short_code = new_qr_token()
    token = QrToken(
        token_hash=sha256_hex(raw_token),
        short_code_hash=sha256_hex(short_code),
        created_by=owner.id,
        created_at=now,
        expires_at=now + timedelta(seconds=ttl),
    )
    db.add(token)
    db.flush()
    write_audit(db, owner, "attendance.qr_generated", entity_type="qr_token", entity_id=token.id, after={"ttl_seconds": ttl, "expires_at": token.expires_at.isoformat()})
    return {
        "id": str(token.id),
        "qr_payload": raw_token,
        "short_code": short_code,
        "ttl_seconds": ttl,
        "expires_at": token.expires_at,
        "server_time": now,
    }


def resolve_token(db: Session, raw_code: str) -> QrToken:
    code = (raw_code or "").strip()
    if "t=" in code:
        from urllib.parse import parse_qs, urlparse

        parsed = parse_qs(urlparse(code).query)
        if parsed.get("t"):
            code = parsed["t"][0].strip()
    if not code:
        raise unprocessable("CODE_REQUIRED", "Enter the check-in code shown at the gym.")
    if len(code) == 8:
        token = db.scalar(select(QrToken).where(QrToken.short_code_hash == sha256_hex(code.upper())))
    else:
        token = db.scalar(select(QrToken).where(QrToken.token_hash == sha256_hex(code)))
    if token is None:
        raise AppError(404, "QR_TOKEN_INVALID", "That code isn't recognised. Ask the desk to show a fresh code.")
    return token


def _validate_token(token: QrToken, now: datetime) -> None:
    if token.revoked_at is not None:
        raise AppError(410, "QR_TOKEN_REVOKED", "That code was replaced. Ask the desk to show a fresh code.")
    if token.expires_at <= now:
        raise AppError(410, "QR_TOKEN_EXPIRED", "That code expired. Ask the desk to show a fresh code.")


def _today_attendance(db: Session, member_id: uuid.UUID, day: date, lock: bool = False) -> Attendance | None:
    stmt = select(Attendance).where(Attendance.member_user_id == member_id, Attendance.business_date == day)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def checkin_with_code(db: Session, member: User, raw_code: str, *, request_id: str | None = None, ip: str | None = None) -> dict[str, Any]:
    now = utcnow()
    token = resolve_token(db, raw_code)
    token = db.execute(select(QrToken).where(QrToken.id == token.id).with_for_update()).scalar_one()
    _validate_token(token, now)
    today = ist_today(now)
    eligible, _membership, status = ms.is_eligible(db, member.id, today)
    if not eligible:
        message = "Your membership is suspended. Please contact the gym." if status == "SUSPENDED" else "An active membership is required to check in."
        raise AppError(403, "MEMBERSHIP_INACTIVE", message, {"membership_status": status})
    existing = _today_attendance(db, member.id, today, lock=True)
    if existing is not None:
        if existing.status == "VERIFIED":
            raise AppError(409, "ALREADY_VERIFIED", "You're already checked in today.", {"attendance_id": str(existing.id)})
        previous = existing.status
        existing.status = "VERIFIED"
        existing.method = "QR"
        existing.checked_in_at = now
        existing.qr_token_id = token.id
        existing.verified_by = None
        existing.notes = f"Upgraded from {previous} to verified via QR"
        existing.updated_at = now
        write_audit(
            db,
            member,
            "attendance.upgraded_to_verified",
            entity_type="attendance",
            entity_id=existing.id,
            before={"status": previous},
            after={"status": "VERIFIED", "method": "QR"},
            request_id=request_id,
            ip=ip,
        )
        db.flush()
        return {"attendance": existing, "upgraded": True, "first_checkin": False}
    row = Attendance(
        member_user_id=member.id,
        business_date=today,
        status="VERIFIED",
        method="QR",
        checked_in_at=now,
        qr_token_id=token.id,
        notes=None,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:  # concurrent check-in for same member/date
        db.rollback()
        existing = _today_attendance(db, member.id, today)
        details = {"attendance_id": str(existing.id)} if existing is not None else None
        raise AppError(409, "ALREADY_VERIFIED", "You're already checked in today.", details) from exc
    return {"attendance": row, "upgraded": False, "first_checkin": True}


def streak_stats(db: Session, member_id: uuid.UUID, today: date | None = None) -> dict[str, Any]:
    today = today or ist_today()
    rows = list(
        db.scalars(
            select(Attendance).where(
                Attendance.member_user_id == member_id,
                Attendance.status.in_(("VERIFIED", "SELF_REPORTED")),
            )
        ).all()
    )
    verified = sorted({a.business_date for a in rows if a.status == "VERIFIED"})
    self_dates = {a.business_date for a in rows if a.status == "SELF_REPORTED"}
    vset = set(verified)
    anchor = today if today in vset else today - timedelta(days=1)
    current = 0
    cursor = anchor
    while cursor in vset:
        current += 1
        cursor -= timedelta(days=1)
    longest = 0
    run = 0
    prev: date | None = None
    for d in verified:
        if prev is not None and d == prev + timedelta(days=1):
            run += 1
        else:
            run = 1
        longest = max(longest, run)
        prev = d
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    return {
        "current_streak": current,
        "longest_streak": longest,
        "verified_total": len(verified),
        "week_verified": sum(1 for d in verified if week_start <= d <= today),
        "month_verified": sum(1 for d in verified if month_start <= d <= today),
        "month_self_reported": sum(1 for d in self_dates if month_start <= d <= today),
        "verified_dates": [d.isoformat() for d in verified],
    }


def leaderboard(db: Session, period: str = "week", limit: int = 20, today: date | None = None) -> dict[str, Any]:
    today = today or ist_today()
    start = today.replace(day=1) if period == "month" else today - timedelta(days=today.weekday())
    rows = db.execute(
        select(User, MemberProfile)
        .join(MemberProfile, MemberProfile.user_id == User.id)
        .where(User.role == "MEMBER", User.status == "ACTIVE", MemberProfile.leaderboard_opt_in.is_(True))
    ).all()
    counts = dict(
        db.execute(
            select(Attendance.member_user_id, func.count())
            .where(Attendance.status == "VERIFIED", Attendance.business_date >= start, Attendance.business_date <= today)
            .group_by(Attendance.member_user_id)
        ).all()
    )
    entries = []
    for user, profile in rows:
        name = (profile.leaderboard_name or user.full_name.split(" ")[0]).strip()[:24]
        entries.append({"member_user_id": str(user.id), "display_name": name, "verified_days": int(counts.get(user.id, 0))})
    entries.sort(key=lambda e: (-e["verified_days"], e["display_name"].lower(), sha256_hex(e["member_user_id"])))
    for i, e in enumerate(entries, start=1):
        e["rank"] = i
    return {"period": period, "starts_on": start.isoformat(), "ends_on": today.isoformat(), "entries": entries[:limit], "total_opted_in": len(entries)}


def ensure_self_report_prompts(db: Session, now: datetime | None = None) -> int:
    """Create self-report prompts after the IST cutoff for active members without a verified visit."""
    now = now or utcnow()
    if not bool(get_setting(db, "self_report_enabled", True)):
        return 0
    cutoff = int(get_setting(db, "self_report_cutoff_hour", 20))
    ist_now = to_ist(now)
    if ist_now.hour < cutoff:
        return 0
    today = ist_now.date()
    active_ids = []
    member_ids = db.scalars(select(User.id).where(User.role == "MEMBER", User.status == "ACTIVE")).all()
    for mid in member_ids:
        eligible, _, _ = ms.is_eligible(db, mid, today)
        if eligible:
            active_ids.append(mid)
    if not active_ids:
        return 0
    verified_ids = set(
        db.scalars(select(Attendance.member_user_id).where(Attendance.business_date == today, Attendance.status == "VERIFIED")).all()
    )
    existing = set(
        db.scalars(select(SelfReportPrompt.member_user_id).where(SelfReportPrompt.business_date == today)).all()
    )
    created = 0
    for mid in active_ids:
        if mid in verified_ids or mid in existing:
            continue
        try:
            with db.begin_nested():
                db.add(SelfReportPrompt(member_user_id=mid, business_date=today))
                db.flush()
            created += 1
        except IntegrityError:
            continue
    return created


def today_state(db: Session, member: User, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    today = ist_today(now)
    attendance = _today_attendance(db, member.id, today)
    eligible, _membership, status = ms.is_eligible(db, member.id, today)
    prompt = db.scalar(select(SelfReportPrompt).where(SelfReportPrompt.member_user_id == member.id, SelfReportPrompt.business_date == today))
    stats = streak_stats(db, member.id, today)
    return {"today": today, "attendance": attendance, "eligible": eligible, "membership_status": status, "prompt": prompt, "stats": stats, "now": now}


def submit_self_report(
    db: Session,
    member: User,
    *,
    prompt_id: uuid.UUID,
    response: str,
    request_id: str | None = None,
    ip: str | None = None,
) -> dict[str, Any]:
    response = (response or "").upper()
    if response not in ("YES", "NO"):
        raise unprocessable("INVALID_RESPONSE", "Response must be YES or NO.")
    prompt = db.execute(select(SelfReportPrompt).where(SelfReportPrompt.id == prompt_id).with_for_update()).scalar_one_or_none()
    if prompt is None or prompt.member_user_id != member.id:
        raise not_found("Prompt not found.")
    today = ist_today()
    if prompt.business_date != today:
        raise conflict("PROMPT_EXPIRED", "This check-in prompt is no longer for today.")
    if prompt.response is not None:
        if prompt.response == response:
            return {"prompt": prompt, "attendance": _today_attendance(db, member.id, today), "idempotent": True}
        raise conflict("SELF_REPORT_ALREADY_ANSWERED", "You've already answered today's check-in prompt.")
    now = utcnow()
    existing = _today_attendance(db, member.id, today, lock=True)
    attendance: Attendance | None = existing
    if response == "YES":
        if existing is not None and existing.status == "VERIFIED":
            raise conflict("ALREADY_VERIFIED", "You're already verified at the gym today.", {"attendance_id": str(existing.id)})
        if existing is None:
            attendance = Attendance(
                member_user_id=member.id,
                business_date=today,
                status="SELF_REPORTED",
                method="SELF_REPORT",
                checked_in_at=now,
                notes="Self-reported via app — not verified at the gym",
            )
            db.add(attendance)
            db.flush()
    else:
        # Guard: answering NO when a verified record exists is inconsistent.
        if existing is not None and existing.status == "VERIFIED":
            raise conflict("ALREADY_VERIFIED", "A verified visit already exists for today.")
    prompt.response = response
    prompt.responded_at = now
    db.flush()
    return {"prompt": prompt, "attendance": attendance, "idempotent": False}


def manual_mark(
    db: Session,
    owner: User,
    *,
    member_id: uuid.UUID,
    business_date: date | None,
    note: str,
    action: str = "VERIFY",
    request_id: str | None = None,
    ip: str | None = None,
) -> dict[str, Any]:
    if not note or len(note.strip()) < 3:
        raise unprocessable("NOTE_REQUIRED", "A note is required for manual attendance changes.")
    member = db.get(User, member_id)
    if member is None or member.role != "MEMBER":
        raise not_found("Member not found.")
    today = ist_today()
    day = business_date or today
    if day > today:
        raise unprocessable("INVALID_DATE", "Attendance cannot be recorded for a future date.")
    action = action.upper()
    if action not in ("VERIFY", "REJECT"):
        raise unprocessable("INVALID_ACTION", "Action must be VERIFY or REJECT.")
    existing = _today_attendance(db, member.id, day, lock=True)
    now = utcnow()
    if action == "VERIFY":
        if existing is not None and existing.status == "VERIFIED":
            raise conflict("ALREADY_VERIFIED", "This member already has verified attendance for that date.", {"attendance_id": str(existing.id)})
        if existing is None:
            row = Attendance(
                member_user_id=member.id,
                business_date=day,
                status="VERIFIED",
                method="MANUAL",
                checked_in_at=now,
                verified_by=owner.id,
                notes=note,
            )
            db.add(row)
            db.flush()
            write_audit(db, owner, "attendance.manual_verified", entity_type="attendance", entity_id=row.id, reason=note, after={"member_user_id": str(member.id), "business_date": day.isoformat()}, request_id=request_id, ip=ip)
            return {"attendance": row, "upgraded": False}
        previous = existing.status
        existing.status = "VERIFIED"
        existing.method = "MANUAL"
        existing.checked_in_at = existing.checked_in_at if previous == "VERIFIED" else now
        existing.verified_by = owner.id
        existing.notes = f"{existing.notes + ' | ' if existing.notes else ''}Manually verified: {note}"
        existing.updated_at = now
        db.flush()
        write_audit(db, owner, "attendance.manual_verified", entity_type="attendance", entity_id=existing.id, reason=note, before={"status": previous}, after={"status": "VERIFIED"}, request_id=request_id, ip=ip)
        return {"attendance": existing, "upgraded": previous != "VERIFIED"}
    # REJECT
    if existing is None:
        raise not_found("No attendance record exists for that date.")
    if existing.status == "VERIFIED":
        raise conflict("ALREADY_VERIFIED", "Verified attendance cannot be rejected; cancel or dispute it explicitly.")
    before = existing.status
    existing.status = "REJECTED"
    existing.verified_by = owner.id
    existing.notes = f"{existing.notes + ' | ' if existing.notes else ''}Rejected: {note}"
    existing.updated_at = now
    db.flush()
    write_audit(db, owner, "attendance.rejected", entity_type="attendance", entity_id=existing.id, reason=note, before={"status": before}, after={"status": "REJECTED"}, request_id=request_id, ip=ip)
    return {"attendance": existing, "upgraded": False}


def create_dispute(db: Session, member: User, attendance_id: uuid.UUID, reason: str) -> AttendanceDispute:
    if not reason or len(reason.strip()) < 5:
        raise unprocessable("REASON_REQUIRED", "Describe the issue with this attendance record.")
    attendance = db.get(Attendance, attendance_id)
    if attendance is None or attendance.member_user_id != member.id:
        raise not_found("Attendance record not found.")
    open_existing = db.scalar(select(AttendanceDispute).where(AttendanceDispute.attendance_id == attendance.id, AttendanceDispute.status == "OPEN"))
    if open_existing is not None:
        raise conflict("DISPUTE_EXISTS", "A dispute for this record is already open.")
    d = AttendanceDispute(attendance_id=attendance.id, member_user_id=member.id, reason=reason.strip())
    db.add(d)
    db.flush()
    return d


def resolve_dispute(db: Session, owner: User, dispute: AttendanceDispute, *, status: str, note: str, request_id: str | None = None, ip: str | None = None) -> AttendanceDispute:
    if dispute.status != "OPEN":
        raise conflict("DISPUTE_CLOSED", "Dispute is already resolved.")
    status = status.upper()
    if status not in ("RESOLVED", "REJECTED"):
        raise unprocessable("INVALID_STATUS", "status must be RESOLVED or REJECTED.")
    if not note or len(note.strip()) < 3:
        raise unprocessable("NOTE_REQUIRED", "A resolution note is required.")
    dispute.status = status
    dispute.resolution_note = note
    dispute.resolved_at = utcnow()
    write_audit(db, owner, "attendance.dispute_resolved", entity_type="attendance_dispute", entity_id=dispute.id, reason=note, after={"status": status}, request_id=request_id, ip=ip)
    db.flush()
    return dispute


def month_calendar(db: Session, member_id: uuid.UUID, year: int, month: int) -> list[dict[str, Any]]:

    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    rows = db.scalars(select(Attendance).where(Attendance.member_user_id == member_id, Attendance.business_date >= start, Attendance.business_date < end)).all()
    return [{"date": a.business_date.isoformat(), "status": a.status, "method": a.method} for a in sorted(rows, key=lambda r: r.business_date)]


def random_pick() -> str:
    return secrets.token_hex(2)
