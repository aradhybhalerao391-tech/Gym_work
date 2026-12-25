"""Problem reports: submission, timeline, owner triage and resolution."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from rg_db.models import (
    FileObject,
    ProblemReport,
    ProblemReportEvent,
    Role,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..common import write_audit
from ..errors import conflict, not_found, unprocessable
from ..timeutil import ist_day_bounds_utc, ist_today, utcnow
from .billing import notify

CATEGORIES = ("EQUIPMENT", "TRAINER_BEHAVIOUR", "HYGIENE", "FACILITY", "OTHER")
STATUSES = ("OPEN", "IN_REVIEW", "RESOLVED", "CLOSED")
PRIORITIES = ("LOW", "NORMAL", "HIGH", "URGENT")

# Allowed owner-side status transitions.
TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"IN_REVIEW", "RESOLVED", "CLOSED"},
    "IN_REVIEW": {"OPEN", "RESOLVED", "CLOSED"},
    "RESOLVED": {"IN_REVIEW", "CLOSED"},
    "CLOSED": {"IN_REVIEW"},
}


def _notify_owners(db: Session, type_: str, title: str, body: str, link: str | None = None) -> None:
    owners = db.scalars(select(User).where(User.role.in_((Role.OWNER.value, Role.SUPER_ADMIN.value)), User.status == "ACTIVE")).all()
    for o in owners:
        notify(db, o.id, type_, title, body, link)


def add_event(db: Session, report: ProblemReport, type_: str, message: str | None, actor_id: uuid.UUID | None) -> ProblemReportEvent:
    ev = ProblemReportEvent(report_id=report.id, actor_user_id=actor_id, type=type_, message=message)
    db.add(ev)
    return ev


def create_report(
    db: Session,
    member: User,
    *,
    category: str,
    subject: str,
    description: str,
    attachment_file_id: uuid.UUID | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> ProblemReport:
    category = (category or "").upper()
    if category not in CATEGORIES:
        raise unprocessable("INVALID_CATEGORY", "Choose a valid report category.")
    subject = (subject or "").strip()
    description = (description or "").strip()
    if len(subject) < 3 or len(subject) > 140:
        raise unprocessable("INVALID_SUBJECT", "Subject must be 3–140 characters.")
    if len(description) < 10 or len(description) > 3000:
        raise unprocessable("INVALID_DESCRIPTION", "Describe the issue in at least 10 characters (max 3000).")
    if attachment_file_id is not None:
        f = db.get(FileObject, attachment_file_id)
        if f is None or f.owner_user_id != member.id or f.purpose != "REPORT_ATTACHMENT" or f.status != "READY":
            raise unprocessable("INVALID_ATTACHMENT", "Upload the attachment first, then attach it to the report.")
    report = ProblemReport(
        member_user_id=member.id,
        category=category,
        subject=subject,
        description=description,
        status="OPEN",
        priority="HIGH" if category in ("HYGIENE", "FACILITY") else "NORMAL",
        attachment_file_id=attachment_file_id,
    )
    db.add(report)
    db.flush()
    add_event(db, report, "CREATED", "Report submitted by member.", member.id)
    _notify_owners(db, "REPORT_CREATED", "New problem report", f"{member.full_name}: {subject}", f"/complaints?open={report.id}")
    write_audit(
        db,
        member,
        "report.created",
        entity_type="problem_report",
        entity_id=report.id,
        after={"category": category, "subject": subject, "has_attachment": attachment_file_id is not None},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return report


def report_events(db: Session, report_id: uuid.UUID) -> list[ProblemReportEvent]:
    return list(db.scalars(select(ProblemReportEvent).where(ProblemReportEvent.report_id == report_id).order_by(ProblemReportEvent.created_at)).all())


def member_report(db: Session, member: User, report_id: uuid.UUID) -> ProblemReport:
    r = db.get(ProblemReport, report_id)
    if r is None or r.member_user_id != member.id:
        raise not_found("Report not found.")
    return r


def close_by_member(db: Session, member: User, report: ProblemReport, reason: str | None, request_id: str | None = None, ip: str | None = None) -> ProblemReport:
    if report.status != "RESOLVED":
        raise conflict("INVALID_STATE", "Only a resolved report can be closed by the member. The gym team must resolve it first.")
    before = report.status
    report.status = "CLOSED"
    report.updated_at = utcnow()
    add_event(db, report, "CLOSED", (reason or "Closed by member.").strip()[:1000], member.id)
    write_audit(db, member, "report.closed_by_member", entity_type="problem_report", entity_id=report.id, reason=reason, before={"status": before}, after={"status": "CLOSED"}, request_id=request_id, ip=ip)
    db.flush()
    return report


def update_report(
    db: Session,
    owner: User,
    report: ProblemReport,
    *,
    status: str | None = None,
    priority: str | None = None,
    response: str | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> ProblemReport:
    before = {"status": report.status, "priority": report.priority}
    now = utcnow()
    status_changed = False
    new_status = report.status
    if status is not None:
        new_status = status.upper()
        if new_status not in STATUSES:
            raise unprocessable("INVALID_STATUS", "Unknown report status.")
        if new_status == report.status:
            new_status = report.status
        elif new_status not in TRANSITIONS.get(report.status, set()):
            raise conflict("INVALID_TRANSITION", f"A report cannot move from {report.status} to {new_status}.")
    if priority is not None:
        priority = priority.upper()
        if priority not in PRIORITIES:
            raise unprocessable("INVALID_PRIORITY", "Unknown priority.")
        report.priority = priority
    response_text = None
    if response is not None:
        response_text = response.strip()
        if len(response_text) < 2 or len(response_text) > 2000:
            raise unprocessable("INVALID_RESPONSE", "Response must be 2–2000 characters.")
        add_event(db, report, "RESPONSE", response_text, owner.id)
    if status is not None and new_status != report.status:
        if new_status == "RESOLVED" and not response_text:
            # A resolution response must exist, either now or earlier.
            prior_response = db.scalar(
                select(ProblemReportEvent.id).where(ProblemReportEvent.report_id == report.id, ProblemReportEvent.type == "RESPONSE").limit(1)
            )
            if prior_response is None:
                raise unprocessable("RESPONSE_REQUIRED", "Add a response explaining the resolution before marking it resolved.")
        status_changed = True
        add_event(db, report, f"STATUS_{new_status}", response_text or f"Status changed by gym team to {new_status}.", owner.id)
        report.status = new_status
        if new_status == "RESOLVED":
            report.resolved_at = now
        elif new_status in ("OPEN", "IN_REVIEW"):
            report.resolved_at = None
    report.updated_at = now
    if status_changed or response_text is not None:
        if report.status == "RESOLVED":
            notify(db, report.member_user_id, "REPORT_RESOLVED", "Your report was resolved", response_text or f"“{report.subject}” was marked resolved. Open the app to review and close it.", f"/fitness?report={report.id}")
        elif response_text is not None:
            notify(db, report.member_user_id, "REPORT_RESPONSE", "The gym team replied to your report", response_text, f"/fitness?report={report.id}")
        elif report.status == "IN_REVIEW":
            notify(db, report.member_user_id, "REPORT_UPDATED", "Your report is being reviewed", f"“{report.subject}” is now in review.", f"/fitness?report={report.id}")
        elif report.status == "CLOSED":
            notify(db, report.member_user_id, "REPORT_UPDATED", "Your report was closed", f"“{report.subject}” was closed by the gym team.", f"/fitness?report={report.id}")
    write_audit(
        db,
        owner,
        "report.updated",
        entity_type="problem_report",
        entity_id=report.id,
        before=before,
        after={"status": report.status, "priority": report.priority, "responded": response_text is not None},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return report


def report_stats(db: Session, start_date=None, end_date=None) -> dict[str, Any]:
    today = ist_today()
    end = end_date or today
    start = start_date or (end - timedelta(days=29))
    start_utc, _ = ist_day_bounds_utc(start)
    _, end_utc = ist_day_bounds_utc(end)
    rows = db.scalars(select(ProblemReport).where(ProblemReport.created_at >= start_utc, ProblemReport.created_at < end_utc)).all()
    by_status: dict[str, int] = {s: 0 for s in STATUSES}
    by_category: dict[str, int] = {c: 0 for c in CATEGORIES}
    durations: list[float] = []
    for r in rows:
        by_status[r.status] = by_status.get(r.status, 0) + 1
        by_category[r.category] = by_category.get(r.category, 0) + 1
        if r.resolved_at is not None:
            durations.append((r.resolved_at - r.created_at).total_seconds() / 3600.0)
    backlog = db.scalar(select(func.count()).select_from(ProblemReport).where(ProblemReport.status.in_(("OPEN", "IN_REVIEW")))) or 0
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "total": len(rows),
        "by_status": by_status,
        "by_category": by_category,
        "avg_resolution_hours": round(sum(durations) / len(durations), 2) if durations else None,
        "open_backlog": int(backlog),
        "empty": len(rows) == 0,
    }
