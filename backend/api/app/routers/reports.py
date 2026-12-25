"""Problem report endpoints (member submission/tracking and owner triage)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from rg_db.models import FileObject, ProblemReport, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import providers
from ..common import write_audit
from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member, require_owner
from ..errors import not_found
from ..serializers import report_out
from ..services import reports as svc

router = APIRouter(tags=["reports"])


def _events(db: Session, report_id: uuid.UUID):
    return svc.report_events(db, report_id)


# ---------------------------------------------------------------------------
# Member
# ---------------------------------------------------------------------------


@router.get("/me/reports")
def my_reports(
    status: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    stmt = select(ProblemReport).where(ProblemReport.member_user_id == ctx.user.id)
    if status:
        stmt = stmt.where(ProblemReport.status == status.upper())
    rows = db.scalars(stmt.order_by(ProblemReport.created_at.desc()).offset(offset).limit(limit)).all()
    return {"data": [report_out(r) for r in rows]}


class ReportBody(BaseModel):
    category: str = Field(min_length=3, max_length=32)
    subject: str = Field(min_length=3, max_length=140)
    description: str = Field(min_length=10, max_length=3000)
    attachment_file_id: uuid.UUID | None = None


@router.post("/me/reports", status_code=201)
def create_my_report(body: ReportBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = svc.create_report(
        db,
        ctx.user,
        category=body.category,
        subject=body.subject,
        description=body.description,
        attachment_file_id=body.attachment_file_id,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return report_out(r)


@router.get("/me/reports/{report_id}")
def get_my_report(report_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = svc.member_report(db, ctx.user, report_id)
    out = report_out(r, events=_events(db, r.id))
    if r.attachment_file_id:
        f = db.get(FileObject, r.attachment_file_id)
        if f is not None and f.status == "READY":
            out["attachment_url"] = providers.sign_private_file(get_settings(), str(f.id), str(ctx.user.id))
    return out


class CloseBody(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


@router.post("/me/reports/{report_id}/close")
def close_my_report(report_id: uuid.UUID, body: CloseBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = svc.member_report(db, ctx.user, report_id)
    r = svc.close_by_member(db, ctx.user, r, body.reason, request_id=request_id(request), ip=client_ip(request))
    return report_out(r, events=_events(db, r.id))


# ---------------------------------------------------------------------------
# Owner
# ---------------------------------------------------------------------------


@router.get("/owner/reports")
def owner_reports(
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    stmt = select(ProblemReport, User).join(User, User.id == ProblemReport.member_user_id)
    from sqlalchemy import func

    count_stmt = select(func.count()).select_from(ProblemReport)
    filters = []
    if status:
        filters.append(ProblemReport.status == status.upper())
    if category:
        filters.append(ProblemReport.category == category.upper())
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(ProblemReport.created_at.desc()).offset(offset).limit(limit)).all()
    return {
        "data": [report_out(r, member=u) for r, u in rows],
        "total": total,
        "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None},
    }


@router.get("/owner/reports/stats")
def owner_report_stats(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return svc.report_stats(db, date_from, date_to)


@router.get("/owner/reports/{report_id}")
def owner_report_detail(report_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = db.get(ProblemReport, report_id)
    if r is None:
        raise not_found("Report not found.")
    member = db.get(User, r.member_user_id)
    out = report_out(r, member=member, events=_events(db, r.id))
    if r.attachment_file_id:
        f = db.get(FileObject, r.attachment_file_id)
        if f is not None and f.status == "READY":
            out["attachment_url"] = providers.sign_private_file(get_settings(), str(f.id), str(ctx.user.id))
            out["attachment_expires_in"] = get_settings().storage_signed_url_ttl_seconds
            write_audit(
                db,
                ctx.user,
                "report.attachment_accessed",
                entity_type="problem_report",
                entity_id=r.id,
                after={"file_id": str(f.id)},
                request_id=request_id(request),
                ip=client_ip(request),
            )
    return out


class ReportUpdateBody(BaseModel):
    status: str | None = Field(default=None, max_length=16)
    priority: str | None = Field(default=None, max_length=16)
    response: str | None = Field(default=None, max_length=2000)


@router.patch("/owner/reports/{report_id}")
def owner_report_update(report_id: uuid.UUID, body: ReportUpdateBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = db.get(ProblemReport, report_id)
    if r is None:
        raise not_found("Report not found.")
    r = svc.update_report(
        db,
        ctx.user,
        r,
        status=body.status,
        priority=body.priority,
        response=body.response,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    member = db.get(User, r.member_user_id)
    return report_out(r, member=member, events=_events(db, r.id))
