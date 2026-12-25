"""Owner command center endpoints: dashboard, members, payments, analytics, forecast, alerts, admin."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

import crowd
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import (
    Attendance,
    EmergencyAlert,
    Membership,
    Payment,
    PaymentWebhookEvent,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import cache, ratelimit
from ..common import run_idempotent, write_audit
from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_owner, require_recent_reauth, require_super_admin
from ..errors import not_found, unprocessable
from ..serializers import (
    alert_out,
    attendance_out,
    delivery_out,
    dt,
    membership_out,
    model_out,
    payment_out,
    prediction_out,
    refund_out,
    report_out,
)
from ..services import alerts as alert_service
from ..services import analytics as analytics_service
from ..services import billing, owner_ops
from ..services import memberships as ms
from ..services import reports as report_service
from ..timeutil import ist_today, to_ist

router = APIRouter(tags=["owner"])


def _paged(data: list[Any], total: int, limit: int, offset: int) -> dict[str, Any]:
    return {"data": data, "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


@router.get("/owner/dashboard/summary")
def dashboard(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    # Tests mutate rows directly through the ORM (bypassing service invalidation)
    # and expect read-after-write consistency; production uses the short TTL cache.
    if not settings.is_test:
        cached = cache.cache_get(cache.KEY_OWNER_DASHBOARD)
        if isinstance(cached, dict):
            return cached
    summary = analytics_service.dashboard_summary(db)
    if not settings.is_test:
        cache.cache_set(cache.KEY_OWNER_DASHBOARD, summary, settings.cache_ttl_dashboard_seconds)
    return summary


@router.get("/owner/ops/metrics")
def ops_metrics(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Authenticated operational metrics: latency percentiles, DB/Redis ping, outbox depth, breakers."""
    import time as _time

    from rg_db.models import OutboxEvent
    from sqlalchemy import text as _text

    from ..observability import latency_tracker
    from ..resilience import breakers_snapshot

    t0 = _time.perf_counter()
    db_ok = True
    try:
        db.execute(_text("SELECT 1"))
    except Exception:
        db_ok = False
    db_ping_ms = round((_time.perf_counter() - t0) * 1000.0, 2)

    t1 = _time.perf_counter()
    redis_ok = ratelimit.redis_health()
    redis_ping_ms = round((_time.perf_counter() - t1) * 1000.0, 2)

    outbox_rows = db.execute(select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status)).all()
    outbox = {status: int(count) for status, count in outbox_rows}

    return {
        "api": latency_tracker.snapshot(),
        "dependencies": {
            "database": {"ok": db_ok, "ping_ms": db_ping_ms},
            "redis": {"ok": redis_ok, "ping_ms": redis_ping_ms},
        },
        "outbox": {
            "pending": outbox.get("PENDING", 0),
            "processing": outbox.get("PROCESSING", 0),
            "processed": outbox.get("PROCESSED", 0),
            "dead": outbox.get("DEAD", 0),
        },
        "circuit_breakers": breakers_snapshot(),
    }


# ---------------------------------------------------------------------------
# Members
# ---------------------------------------------------------------------------


@router.get("/owner/members")
def list_members(
    query: str | None = Query(default=None, max_length=120),
    membership_status: str | None = Query(default=None),
    plan_code: str | None = Query(default=None),
    joined_from: date | None = Query(default=None),
    joined_to: date | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return owner_ops.list_members(
        db,
        query=query,
        membership_status=membership_status,
        plan_code=plan_code,
        joined_from=joined_from,
        joined_to=joined_to,
        limit=limit,
        offset=offset,
    )


@router.get("/owner/members/{member_id}")
def member_detail(member_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return owner_ops.member_detail(db, member_id)


class MemberPatch(BaseModel):
    status: str | None = Field(default=None, max_length=16)
    notes: str | None = Field(default=None, max_length=2000)


@router.patch("/owner/members/{member_id}")
def patch_member(member_id: uuid.UUID, body: MemberPatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    owner_ops.update_member(db, ctx.user, member_id, status=body.status, notes=body.notes, request_id=request_id(request), ip=client_ip(request))
    return owner_ops.member_detail(db, member_id)


class MemberCreateBody(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=6, max_length=20)
    email: str | None = Field(default=None, max_length=254)
    username: str | None = Field(default=None, max_length=64)


@router.post("/owner/members", status_code=201)
def create_member(
    body: MemberCreateBody,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    member, username, temporary_password = owner_ops.create_member(
        db,
        ctx.user,
        full_name=body.full_name,
        phone=body.phone,
        email=body.email,
        username=body.username,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return {
        "member": owner_ops.member_summary(db, member),
        "credentials": {"username": username, "temporary_password": temporary_password},
        "must_change_password": True,
    }


class MemberResetCredentialsBody(BaseModel):
    username: str | None = Field(default=None, max_length=64)
    new_password: str | None = Field(default=None, max_length=200)


@router.post("/owner/members/{member_id}/reset-credentials")
def reset_member_credentials(
    member_id: uuid.UUID,
    request: Request,
    body: MemberResetCredentialsBody | None = None,
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    username, next_password = owner_ops.reset_member_credentials(
        db,
        ctx.user,
        member_id,
        username=body.username if body else None,
        new_password=body.new_password if body else None,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return {
        "credentials": {"username": username, "temporary_password": next_password},
        "must_change_password": True,
    }


@router.post("/owner/members/{member_id}/revoke-sessions")
def revoke_member_sessions(
    member_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    revoked = owner_ops.revoke_member_sessions(db, ctx.user, member_id, request_id=request_id(request), ip=client_ip(request))
    return {"revoked": revoked}


@router.get("/owner/members/{member_id}/attendance")
def member_attendance(
    member_id: uuid.UUID,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = owner_ops.member_attendance(db, member_id, date_from, date_to)
    return {"data": [attendance_out(a) for a in rows]}


@router.get("/owner/members/{member_id}/memberships")
def member_memberships(member_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"data": owner_ops.member_memberships_with_events(db, member_id)}


@router.get("/owner/members/{member_id}/payments")
def member_payments(member_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"data": owner_ops.member_payments(db, member_id)}


@router.get("/owner/members/{member_id}/reports")
def member_reports(member_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = owner_ops.member_reports(db, member_id)
    return {"data": [report_out(r, events=report_service.report_events(db, r.id)) for r in rows]}


def _membership_for_action(db: Session, member_id: uuid.UUID, membership_id: uuid.UUID | None) -> Membership:
    if membership_id is not None:
        m = db.get(Membership, membership_id)
        if m is None or m.member_user_id != member_id:
            raise not_found("Membership not found for this member.")
        return m
    current, _, scheduled = owner_ops._current_effective(db, member_id, ist_today())
    chosen = scheduled or current
    if chosen is None:
        raise not_found("This member has no membership to change.")
    return chosen


class ExtendBody(BaseModel):
    days: int = Field(ge=1, le=365)
    reason: str = Field(min_length=3, max_length=500)
    membership_id: uuid.UUID | None = None


@router.post("/owner/members/{member_id}/membership/extend")
def extend_membership(
    member_id: uuid.UUID,
    body: ExtendBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    payload = body.model_dump(mode="json")

    def handler() -> tuple[int, Any]:
        m = _membership_for_action(db, member_id, body.membership_id)
        m = ms.extend_membership(db, ctx.user, m, body.days, body.reason, request_id=request_id(request), ip=client_ip(request))
        return 200, membership_out(m)

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint=f"POST /owner/members/{member_id}/membership/extend", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


class ReasonBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    membership_id: uuid.UUID | None = None


@router.post("/owner/members/{member_id}/membership/suspend")
def suspend_membership(member_id: uuid.UUID, body: ReasonBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    m = _membership_for_action(db, member_id, body.membership_id)
    m = ms.suspend_membership(db, ctx.user, m, body.reason, request_id=request_id(request), ip=client_ip(request))
    return membership_out(m)


@router.post("/owner/members/{member_id}/membership/resume")
def resume_membership(member_id: uuid.UUID, body: ReasonBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    m = _membership_for_action(db, member_id, body.membership_id)
    m = ms.resume_membership(db, ctx.user, m, body.reason, request_id=request_id(request), ip=client_ip(request))
    return membership_out(m)


@router.post("/owner/members/{member_id}/membership/cancel")
def cancel_membership(member_id: uuid.UUID, body: ReasonBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    require_recent_reauth(ctx, db)
    m = _membership_for_action(db, member_id, body.membership_id)
    m = ms.cancel_membership(db, ctx.user, m, body.reason, request_id=request_id(request), ip=client_ip(request))
    return membership_out(m)


class ActivatePaymentBody(BaseModel):
    payment_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=500)


@router.post("/owner/members/{member_id}/membership/activate-from-payment")
def activate_payment(member_id: uuid.UUID, body: ActivatePaymentBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    payment = db.get(Payment, body.payment_id)
    if payment is None or payment.member_user_id != member_id:
        raise not_found("Payment not found for this member.")
    m = billing.activate_from_payment(db, ctx.user, payment, body.reason, request_id=request_id(request), ip=client_ip(request))
    return membership_out(m)


class OfflinePaymentBody(BaseModel):
    plan_code: str = Field(min_length=2, max_length=32)
    method: Literal["CASH", "OTHER"] = "CASH"
    reference: str | None = Field(default=None, max_length=120)
    paid_on: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    amount_inr: Decimal | None = None


@router.post("/owner/members/{member_id}/payments/offline")
def record_offline(
    member_id: uuid.UUID,
    body: OfflinePaymentBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    payload = body.model_dump(mode="json")

    def handler() -> tuple[int, Any]:
        payment, membership = billing.record_offline_payment(
            db,
            ctx.user,
            member_user_id=member_id,
            plan_code=body.plan_code,
            method=body.method,
            reference=body.reference,
            paid_on=body.paid_on or ist_today(),
            amount_override=body.amount_inr,
            note=body.notes,
            request_id=request_id(request),
            ip=client_ip(request),
        )
        return 201, {"payment": payment_out(payment), "membership": membership_out(membership) if membership else None}

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint=f"POST /owner/members/{member_id}/payments/offline", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


class NotifyBody(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    body: str = Field(min_length=3, max_length=1000)


@router.post("/owner/members/{member_id}/notifications", status_code=202)
def notify_member(member_id: uuid.UUID, body: NotifyBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    n = owner_ops.send_member_notification(db, ctx.user, member_id, title=body.title, body=body.body, request_id=request_id(request), ip=client_ip(request))
    return {"id": str(n.id), "status": "QUEUED_IN_APP", "note": "Stored as an in-app notification. Push/SMS are only sent by configured providers."}


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------


@router.get("/owner/plans")
def owner_plans(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"data": [owner_ops.plan_payload(p) for p in owner_ops.list_plans(db)]}


class PlanBody(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=80)
    price_inr: Decimal | None = None
    price: Decimal | None = None
    duration_days: int = Field(ge=1, le=3660)
    active: bool = True
    is_active: bool | None = None


@router.post("/owner/plans", status_code=201)
def create_plan(
    body: PlanBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    price = body.price_inr if body.price_inr is not None else body.price
    if price is None:
        raise unprocessable("PRICE_REQUIRED", "A plan price is required.")
    payload = body.model_dump(mode="json")

    def handler() -> tuple[int, Any]:
        active = body.is_active if body.is_active is not None else body.active
        p = owner_ops.create_plan(db, ctx.user, code=body.code, name=body.name, price=price, duration_days=body.duration_days, active=active, request_id=request_id(request), ip=client_ip(request))
        return 201, owner_ops.plan_payload(p)

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint="POST /owner/plans", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


class PlanPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    price_inr: Decimal | None = None
    price: Decimal | None = None
    duration_days: int | None = Field(default=None, ge=1, le=3660)
    active: bool | None = None
    is_active: bool | None = None


@router.patch("/owner/plans/{plan_id}")
def update_plan(
    plan_id: uuid.UUID,
    body: PlanPatch,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    payload = body.model_dump(mode="json", exclude_unset=True)

    def handler() -> tuple[int, Any]:
        data = body.model_dump(exclude_unset=True)
        if "price_inr" in data and "price" not in data:
            data["price"] = data.pop("price_inr")
        if "is_active" in data and "active" not in data:
            data["active"] = data.pop("is_active")
        p = owner_ops.update_plan(db, ctx.user, plan_id, data, request_id=request_id(request), ip=client_ip(request))
        return 200, owner_ops.plan_payload(p)

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint=f"PATCH /owner/plans/{plan_id}", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


# ---------------------------------------------------------------------------
# Payments & reconciliation
# ---------------------------------------------------------------------------


@router.get("/owner/payments")
def owner_payments(
    status: str | None = Query(default=None),
    method: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    query: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return owner_ops.list_payments(db, status=status, method=method, provider=provider, date_from=date_from, date_to=date_to, query=query, limit=limit, offset=offset)


@router.get("/owner/payments/{payment_id}")
def owner_payment_detail(payment_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise not_found("Payment not found.")
    return owner_ops.payment_detail(db, payment)


@router.get("/owner/payments/{payment_id}/receipt")
def owner_payment_receipt(payment_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from ..services.receipts import get_or_create_receipt

    payment = db.get(Payment, payment_id)
    if payment is None:
        raise not_found("Payment not found.")
    member = db.get(User, payment.member_user_id)
    if member is None:
        raise not_found("Payment member not found.")
    f, url = get_or_create_receipt(db, payment, member, signer_user_id=ctx.user.id)
    write_audit(
        db,
        ctx.user,
        "payment.receipt_accessed",
        entity_type="payment",
        entity_id=payment.id,
        after={"file_id": str(f.id), "member_user_id": str(member.id)},
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return {"file_id": str(f.id), "url": url, "expires_in": get_settings().storage_signed_url_ttl_seconds, "content_type": "application/pdf"}


class RefundBody(BaseModel):
    amount_inr: Decimal
    reason: str = Field(min_length=3, max_length=500)


@router.post("/owner/payments/{payment_id}/refund", status_code=201)
def refund_payment(
    payment_id: uuid.UUID,
    body: RefundBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    require_recent_reauth(ctx, db)
    payload = body.model_dump(mode="json")

    def handler() -> tuple[int, Any]:
        refund = billing.refund_payment(db, ctx.user, payment_id, body.amount_inr, body.reason, request_id=request_id(request), ip=client_ip(request))
        return 201, refund_out(refund)

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint=f"POST /owner/payments/{payment_id}/refund", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


@router.post("/owner/payments/{payment_id}/reconcile")
def reconcile_payment(payment_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise not_found("Payment not found.")
    return billing.reconcile_payment(db, ctx.user, payment, request_id=request_id(request), ip=client_ip(request))


@router.get("/owner/reconciliation")
def reconciliation(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    total = int(db.scalar(select(func.count()).select_from(Payment).where(Payment.provider == "RAZORPAY", Payment.status.in_(("CREATED", "PENDING")))) or 0)
    rows = db.scalars(select(Payment).where(Payment.provider == "RAZORPAY", Payment.status.in_(("CREATED", "PENDING"))).order_by(Payment.created_at.desc()).offset(offset).limit(limit)).all()
    webhooks = db.scalars(select(PaymentWebhookEvent).order_by(PaymentWebhookEvent.received_at.desc()).limit(10)).all()
    return {
        "data": [
            {
                "payment": payment_out(p),
                "open_mismatch": True,
                "reason": "Gateway payment has not been confirmed locally. Use Reconcile to fetch provider state.",
            }
            for p in rows
        ],
        "total": total,
        "recent_webhook_events": [
            {"id": str(w.id), "event_id": w.event_id, "event_type": w.event_type, "status": w.status, "received_at": dt(w.received_at), "processed_at": dt(w.processed_at)}
            for w in webhooks
        ],
        "note": "Only unresolved gateway payments are listed. Nothing is marked reconciled automatically.",
    }


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


def _range_params(range_: str | None, date_from: date | None, date_to: date | None) -> tuple[date, date, str]:
    return analytics_service.parse_range(range_, date_from, date_to)


@router.get("/owner/analytics/attendance")
def analytics_attendance(
    range_: str | None = Query(default="30d", alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    start, end, mode = _range_params(range_, date_from, date_to)
    out = analytics_service.attendance_analytics(db, start, end)
    out["range"] = {"preset": mode}
    return out


@router.get("/owner/analytics/revenue")
def analytics_revenue(
    range_: str | None = Query(default="30d", alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    start, end, mode = _range_params(range_, date_from, date_to)
    out = analytics_service.revenue_analytics(db, start, end)
    out["range"] = {"preset": mode}
    return out


@router.get("/owner/analytics/members")
def analytics_members(
    range_: str | None = Query(default="30d", alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    start, end, mode = _range_params(range_, date_from, date_to)
    out = analytics_service.members_analytics(db, start, end)
    out["range"] = {"preset": mode}
    return out


@router.get("/owner/analytics/reports")
def analytics_reports(
    range_: str | None = Query(default="30d", alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    start, end, mode = _range_params(range_, date_from, date_to)
    out = report_service.report_stats(db, start, end)
    out["range"] = {"preset": mode}
    return out


@router.get("/owner/analytics/merchandise")
def analytics_merchandise(
    range_: str | None = Query(default="30d", alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    start, end, mode = _range_params(range_, date_from, date_to)
    out = analytics_service.merchandise_analytics(db, start, end)
    out["range"] = {"preset": mode}
    return out


@router.get("/owner/analytics/overview")
def analytics_overview(
    range_: str | None = Query(default="30d", alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    start, end, mode = _range_params(range_, date_from, date_to)
    return analytics_service.analytics_overview(db, start, end, mode)


# ---------------------------------------------------------------------------
# Crowd forecast
# ---------------------------------------------------------------------------


def _settings_thresholds(db: Session) -> tuple[int, int]:
    from ..common import get_setting

    return int(get_setting(db, "crowd_min_weeks", 8)), int(get_setting(db, "crowd_min_records", 500))


@router.get("/owner/forecast")
def forecast(date_: date | None = Query(default=None, alias="date"), ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    today = ist_today()
    target = date_ or today
    if target < today - timedelta(days=30) or target > today + timedelta(days=14):
        raise unprocessable("INVALID_DATE", "Forecast date must be within 30 days past and 14 days ahead.")
    model = crowd.load_active_model(db)
    min_weeks, min_records = _settings_thresholds(db)
    suff = crowd.data_sufficiency(db, min_weeks, min_records)
    if model is None:
        return {
            "status": "NO_MODEL",
            "target_date": target.isoformat(),
            "predictions": [],
            "data_sufficiency": suff,
            "message": "No trained crowd model exists yet. Train one after enough verified attendance has accumulated.",
        }
    rows = crowd.predict_date(db, model, target)
    if not rows:
        return {
            "status": "MODEL_ARTIFACT_MISSING",
            "target_date": target.isoformat(),
            "predictions": [],
            "model": model_out(model),
            "message": "The active model's artifact is missing on this machine. Retrain to generate a new model.",
        }
    history = crowd.history_totals(db, 30)
    return {
        "status": "OK",
        "target_date": target.isoformat(),
        "model": model_out(model),
        "predictions": [prediction_out(p) for p in rows],
        "data_sufficiency": suff,
        "history": history,
        "disclaimer": "Prediction is a statistical estimate from verified check-ins. It is not a live occupancy count.",
    }


@router.get("/owner/forecast/actuals")
def forecast_actuals(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    today = ist_today()
    end = date_to or today
    start = date_from or (end - timedelta(days=29))
    if start > end:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (end - start).days > 90:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 90 days.")
    rows = db.scalars(
        select(Attendance).where(Attendance.status == "VERIFIED", Attendance.business_date >= start, Attendance.business_date <= end)
    ).all()
    hourly: dict[tuple[str, int], int] = {}
    daily: dict[str, int] = {}
    for a in rows:
        day = a.business_date.isoformat()
        daily[day] = daily.get(day, 0) + 1
        h = to_ist(a.checked_in_at).hour
        hourly[(day, h)] = hourly.get((day, h), 0) + 1
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "daily": [{"date": d, "verified": daily.get(d, 0)} for d in sorted({a.business_date.isoformat() for a in rows})],
        "hourly": [{"date": d, "hour": h, "verified": c} for (d, h), c in sorted(hourly.items())],
        "total_verified": len(rows),
        "empty": len(rows) == 0,
        "note": "Only VERIFIED attendance is included. Self-reported entries are excluded.",
    }


@router.post("/owner/forecast/train", status_code=202)
def train_forecast(
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    ratelimit.rate_limit(f"mltrain:{ctx.user.id}", 3, 600)
    min_weeks, min_records = _settings_thresholds(db)

    def handler() -> tuple[int, Any]:
        result = crowd.train_crowd_model(db, min_weeks, min_records)
        if result["status"] == "INSUFFICIENT_DATA":
            return 202, {
                "status": "INSUFFICIENT_DATA",
                "data_sufficiency": {k: result.get(k) for k in ("sufficient", "available", "required")},
                "message": "There is not enough verified attendance to train honestly. No model was created.",
            }
        return 202, {
            "status": "TRAINED",
            "model": model_out(result["model"]),
            "metrics": result["metrics"],
            "message": "Model trained and activated. Metrics come from a time-based hold-out window.",
        }

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint="POST /owner/forecast/train", payload={}, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


@router.get("/owner/forecast/models")
def forecast_models(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    from rg_db.models import CrowdModel

    total = int(db.scalar(select(func.count()).select_from(CrowdModel)) or 0)
    rows = db.scalars(select(CrowdModel).order_by(CrowdModel.trained_at.desc()).offset(offset).limit(limit)).all()
    return _paged([model_out(m) for m in rows], total, limit, offset)


# ---------------------------------------------------------------------------
# Emergency alerts
# ---------------------------------------------------------------------------


@router.get("/owner/alerts/estimate")
def estimate_alert(audience: str = Query(default="ALL_MEMBERS"), ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return alert_service.estimate_recipients(db, audience)


@router.get("/owner/alerts")
def list_alerts(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    total = int(db.scalar(select(func.count()).select_from(EmergencyAlert)) or 0)
    rows = db.scalars(select(EmergencyAlert).order_by(EmergencyAlert.created_at.desc()).offset(offset).limit(limit)).all()
    data = [alert_out(a, alert_service.alert_counts(db, a.id)) for a in rows]
    return _paged(data, total, limit, offset)


class AlertBody(BaseModel):
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    title: str = Field(min_length=3, max_length=140)
    message: str = Field(min_length=3, max_length=1000)
    audience: Literal["ALL_MEMBERS", "ACTIVE_MEMBERS"] = "ACTIVE_MEMBERS"
    channels: list[Literal["IN_APP", "PUSH", "WHATSAPP"]] = Field(min_length=1)


@router.post("/owner/alerts", status_code=201)
def create_alert(
    body: AlertBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    if body.severity == "CRITICAL":
        require_recent_reauth(ctx, db)
    payload = body.model_dump(mode="json")

    def handler() -> tuple[int, Any]:
        alert = alert_service.create_alert(
            db,
            ctx.user,
            title=body.title,
            message=body.message,
            severity=body.severity,
            audience=body.audience,
            channels=body.channels,
            request_id=request_id(request),
            ip=client_ip(request),
        )
        return 201, alert_out(alert, alert_service.alert_counts(db, alert.id))

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint="POST /owner/alerts", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


@router.get("/owner/alerts/{alert_id}")
def alert_detail(alert_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from rg_db.models import EmergencyAlertDelivery

    alert = db.get(EmergencyAlert, alert_id)
    if alert is None:
        raise not_found("Alert not found.")
    deliveries = db.execute(
        select(EmergencyAlertDelivery, User).join(User, User.id == EmergencyAlertDelivery.user_id).where(EmergencyAlertDelivery.alert_id == alert.id).order_by(EmergencyAlertDelivery.created_at)
    ).all()
    return {
        **alert_out(alert, alert_service.alert_counts(db, alert.id)),
        "deliveries": [delivery_out(d, u) for d, u in deliveries],
    }


@router.post("/owner/alerts/{alert_id}/retry-failed")
def retry_alert(
    alert_id: uuid.UUID,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    def handler() -> tuple[int, Any]:
        alert = alert_service.retry_failed(db, ctx.user, alert_id, request_id=request_id(request), ip=client_ip(request))
        return 200, {"alert": alert_out(alert, alert_service.alert_counts(db, alert.id)), "requeued": alert_service.alert_counts(db, alert.id).get("pending", 0)}

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint=f"POST /owner/alerts/{alert_id}/retry-failed", payload={}, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


class CancelAlertBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/owner/alerts/{alert_id}/cancel")
def cancel_alert(alert_id: uuid.UUID, body: CancelAlertBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    require_recent_reauth(ctx, db)
    alert = alert_service.cancel_alert(db, ctx.user, alert_id, body.reason, request_id=request_id(request), ip=client_ip(request))
    return alert_out(alert, alert_service.alert_counts(db, alert.id))


# ---------------------------------------------------------------------------
# Audit, settings, users, data requests
# ---------------------------------------------------------------------------


@router.get("/owner/audit-logs")
def audit_logs(
    actor_id: uuid.UUID | None = Query(default=None),
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return owner_ops.list_audit_logs(db, ctx.user, actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id, date_from=date_from, date_to=date_to, limit=limit, offset=offset)


@router.get("/owner/settings")
def get_settings_endpoint(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return owner_ops.settings_payload(db)


class SettingItem(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    value: Any


class SettingsBody(BaseModel):
    settings: list[SettingItem] = Field(min_length=1)


@router.patch("/owner/settings")
def update_settings_endpoint(
    body: SettingsBody | list[SettingItem],
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    items = body.settings if isinstance(body, SettingsBody) else body
    return owner_ops.update_settings(db, ctx.user, [i.model_dump() for i in items], request_id=request_id(request), ip=client_ip(request))


@router.get("/owner/users")
def list_owner_users(ctx: AuthContext = Depends(require_super_admin), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"data": [owner_ops.owner_user_payload(u) for u in owner_ops.list_owner_users(db)]}


class OwnerUserBody(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    role: Literal["OWNER", "SUPER_ADMIN"]
    password: str = Field(min_length=10, max_length=200)
    phone: str | None = Field(default=None, max_length=20)


@router.post("/owner/users", status_code=201)
def create_owner_user(
    body: OwnerUserBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    payload = body.model_dump(exclude={"password"}) | {"password_provided": True}

    def handler() -> tuple[int, Any]:
        u = owner_ops.create_owner_user(db, ctx.user, full_name=body.full_name, email=body.email, role=body.role, password=body.password, phone=body.phone, request_id=request_id(request), ip=client_ip(request))
        return 201, owner_ops.owner_user_payload(u)

    status_code, result, replayed = run_idempotent(db, key=idempotency_key, user_id=ctx.user.id, endpoint="POST /owner/users", payload=payload, handler=handler)
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


class OwnerUserPatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    role: Literal["OWNER", "SUPER_ADMIN"] | None = None
    status: Literal["ACTIVE", "SUSPENDED"] | None = None


@router.patch("/owner/users/{user_id}")
def patch_owner_user(user_id: uuid.UUID, body: OwnerUserPatch, request: Request, ctx: AuthContext = Depends(require_super_admin), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    u = owner_ops.update_owner_user(db, ctx.user, user_id, full_name=body.full_name, role=body.role, status=body.status, request_id=request_id(request), ip=client_ip(request))
    return owner_ops.owner_user_payload(u)


class ResetPasswordBody(BaseModel):
    new_password: str = Field(min_length=10, max_length=200)


@router.post("/owner/users/{user_id}/reset-password", status_code=204)
def reset_owner_password(user_id: uuid.UUID, body: ResetPasswordBody, request: Request, ctx: AuthContext = Depends(require_super_admin), db: Session = Depends(get_db, scope="function")) -> Response:
    owner_ops.reset_owner_password(db, ctx.user, user_id, body.new_password, request_id=request_id(request), ip=client_ip(request))
    return Response(status_code=204)


@router.get("/owner/data-requests")
def data_requests(
    status: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    return owner_ops.list_data_requests(db, status=status, limit=limit, offset=offset)


class DataRequestPatch(BaseModel):
    status: Literal["IN_PROGRESS", "COMPLETED", "REJECTED"]
    resolution_notes: str = Field(min_length=3, max_length=2000)


@router.patch("/owner/data-requests/{data_request_id}")
def patch_data_request(data_request_id: uuid.UUID, body: DataRequestPatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    require_recent_reauth(ctx, db)
    from ..serializers import data_request_out

    r = owner_ops.update_data_request(db, ctx.user, data_request_id, status=body.status, resolution_notes=body.resolution_notes, request_id=request_id(request), ip=client_ip(request))
    return data_request_out(r)
