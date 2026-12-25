"""Billing service: orders, Razorpay verification, simulator, webhooks, offline payments, refunds."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from rg_db.models import (
    Membership,
    Notification,
    Payment,
    PaymentWebhookEvent,
    Plan,
    Refund,
    Role,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import providers
from ..common import enqueue_outbox, write_audit
from ..config import get_settings
from ..errors import AppError, bad_request, conflict, not_found, service_unavailable, unprocessable
from ..serializers import membership_out, payment_out
from ..timeutil import IST, ist_today, utcnow
from . import memberships as ms


def notify(db: Session, user_id: uuid.UUID, type_: str, title: str, body: str, link: str | None = None) -> Notification:
    n = Notification(user_id=user_id, type=type_, title=title, body=body, link=link)
    db.add(n)
    db.flush()
    return n


def _notify_owners(db: Session, type_: str, title: str, body: str, link: str | None = None) -> None:
    owners = db.scalars(select(User).where(User.role.in_((Role.OWNER.value, Role.SUPER_ADMIN.value)), User.status == "ACTIVE")).all()
    for o in owners:
        notify(db, o.id, type_, title, body, link)


def _lock_payment(db: Session, payment_id: uuid.UUID) -> Payment | None:
    return db.execute(select(Payment).where(Payment.id == payment_id).with_for_update()).scalar_one_or_none()


def _refunded_total(db: Session, payment_id: uuid.UUID) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.payment_id == payment_id, Refund.status.in_(("REQUESTED", "PROCESSING", "PROCESSED")))
    )
    return Decimal(total or 0)


def payment_payload(db: Session, p: Payment) -> dict[str, Any]:
    return payment_out(p, refunded=_refunded_total(db, p.id))


# ---------------------------------------------------------------------------
# Member: create order
# ---------------------------------------------------------------------------


def create_membership_order(db: Session, member: User, plan_code: str) -> dict[str, Any]:
    settings = get_settings()
    plan = db.scalar(select(Plan).where(Plan.code == plan_code.upper(), Plan.active.is_(True)))
    if plan is None:
        raise not_found("Plan not found or inactive.")
    provider = providers.payment_provider_for(settings)
    payment = Payment(
        member_user_id=member.id,
        purpose="MEMBERSHIP",
        provider=provider,
        status="CREATED",
        amount=plan.price,
        currency="INR",
        plan_id=plan.id,
        plan_code=plan.code,
        plan_name=plan.name,
        plan_duration_days=plan.duration_days,
        simulated=provider == "SIMULATOR",
    )
    db.add(payment)
    db.flush()

    if provider == "SIMULATOR":
        if settings.is_production:
            raise service_unavailable("PAYMENTS_UNAVAILABLE", "Payments are not configured.")
        payment.provider_order_id = f"sim_order_{payment.id.hex[:20]}"
        checkout = None
    else:
        try:
            order = providers.razorpay_create_order(
                settings,
                amount=f"{plan.price:.2f}",
                receipt=f"rg_{payment.id.hex[:28]}",
                notes={"payment_id": str(payment.id), "member_id": str(member.id), "plan": plan.code},
            )
        except providers.RazorpayError as exc:
            # Nothing is persisted: the request transaction rolls back on this exception.
            raise service_unavailable("PAYMENT_PROVIDER_UNAVAILABLE", "Payments are temporarily unavailable. No money was collected.") from exc
        payment.provider_order_id = order["id"]
        checkout = {
            "key_id": settings.razorpay_key_id,
            "order_id": order["id"],
            "amount_paise": int(order["amount"]),
            "currency": order.get("currency", "INR"),
            "name": "ROYAL GYM",
            "description": f"{plan.name} membership — {plan.duration_days} days",
        }
    db.flush()
    return {
        "payment_id": str(payment.id),
        "provider": provider,
        "simulated": provider == "SIMULATOR",
        "amount": f"{plan.price:.2f}",
        "currency": "INR",
        "plan": {"id": str(plan.id), "code": plan.code, "name": plan.name, "price": f"{plan.price:.2f}", "duration_days": plan.duration_days},
        "razorpay": checkout,
        "simulation_note": "Development payment simulator — no money is collected and this is not a real Razorpay transaction." if provider == "SIMULATOR" else None,
    }


# ---------------------------------------------------------------------------
# Capture (shared by /verify, simulator and webhooks)
# ---------------------------------------------------------------------------


def _apply_capture(
    db: Session,
    payment: Payment,
    *,
    provider_payment_id: str,
    method: str | None,
    signature_verified: bool,
    simulated: bool,
    actor: User | None = None,
) -> Payment:
    """Idempotently mark a locked payment CAPTURED and activate/schedule the membership."""
    if payment.status == "CAPTURED":
        return payment
    existing = db.scalar(select(Payment).where(Payment.provider_payment_id == provider_payment_id, Payment.id != payment.id))
    if existing is not None:
        raise conflict("DUPLICATE_PROVIDER_PAYMENT", "This provider payment is already linked to another payment.")
    now = utcnow()
    payment.status = "CAPTURED"
    payment.captured_at = payment.captured_at or now
    payment.provider_payment_id = provider_payment_id
    payment.method = method or payment.method or "OTHER"
    payment.signature_verified = signature_verified
    payment.simulated = simulated
    membership: Membership | None = None
    if payment.purpose == "MEMBERSHIP":
        membership = ms.activate_payment(db, payment, actor_id=actor.id if actor else None)
        if membership is not None:
            db.refresh(membership)
            notify(
                db,
                payment.member_user_id,
                "PAYMENT_CAPTURED",
                "Payment received" if not simulated else "Simulated payment recorded",
                f"{payment.plan_name} — {membership.starts_on.strftime('%d %b %Y')} to {membership.ends_on.strftime('%d %b %Y')}.",
                "/membership",
            )
        else:
            _notify_owners(
                db,
                "PAYMENT_NEEDS_ACTIVATION",
                "Captured payment needs activation",
                f"Payment of ₹{payment.amount} was captured while the member's membership is suspended. Resolve and activate it.",
                f"/payments?open={payment.id}",
            )
    write_audit(
        db,
        actor,
        "payment.captured",
        entity_type="payment",
        entity_id=payment.id,
        after={
            "amount": f"{payment.amount:.2f}",
            "provider": payment.provider,
            "provider_payment_id": provider_payment_id,
            "membership_id": str(payment.membership_id) if payment.membership_id else None,
            "simulated": simulated,
        },
    )
    enqueue_outbox(
        db,
        "payment.captured",
        {
            "payment_id": str(payment.id),
            "member_user_id": str(payment.member_user_id),
            "amount": f"{payment.amount:.2f}",
            "membership_id": str(payment.membership_id) if payment.membership_id else None,
        },
    )
    if membership is not None:
        enqueue_outbox(
            db,
            "membership.activated",
            {
                "membership_id": str(membership.id),
                "member_user_id": str(payment.member_user_id),
                "status": membership.status,
                "starts_on": membership.starts_on.isoformat(),
                "ends_on": membership.ends_on.isoformat(),
            },
        )
    db.flush()
    return payment


def verify_result(db: Session, payment: Payment, *, verified: bool, message: str, status_override: str | None = None, idempotent: bool = False) -> dict[str, Any]:
    membership = db.get(Membership, payment.membership_id) if payment.membership_id else None
    blocked = payment.status == "CAPTURED" and payment.purpose == "MEMBERSHIP" and payment.membership_id is None
    return {
        "verified": verified,
        "status": status_override or payment.status,
        "message": message,
        "idempotent": idempotent,
        "membership_blocked": blocked,
        "payment": payment_payload(db, payment),
        "membership": membership_out(membership) if membership else None,
    }


def verify_razorpay_payment(
    db: Session,
    member: User,
    *,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> dict[str, Any]:
    settings = get_settings()
    payment = db.scalar(select(Payment).where(Payment.provider_order_id == razorpay_order_id))
    if payment is None or payment.member_user_id != member.id:
        raise not_found("Payment order not found.")
    if payment.provider != "RAZORPAY":
        raise bad_request("INVALID_PROVIDER", "This payment does not use Razorpay.")
    expected = providers.razorpay_checkout_signature(settings, razorpay_order_id, razorpay_payment_id)
    if not hmac.compare_digest(expected, razorpay_signature or ""):
        raise AppError(400, "PAYMENT_SIGNATURE_INVALID", "We couldn't verify this payment signature.")
    payment = _lock_payment(db, payment.id)
    assert payment is not None
    if payment.status == "CAPTURED":
        return verify_result(db, payment, verified=True, message="Payment already verified.", idempotent=True)

    try:
        remote = providers.razorpay_fetch_payment(settings, razorpay_payment_id)
    except providers.RazorpayError as exc:
        raise service_unavailable("PAYMENT_PROVIDER_UNAVAILABLE", "We couldn't confirm the payment with the provider right now. It will be verified automatically.") from exc

    remote_order = remote.get("order_id")
    remote_status = remote.get("status")
    remote_amount = int(remote.get("amount", -1))
    remote_currency = remote.get("currency")
    expected_paise = int((Decimal(payment.amount) * 100).to_integral_value())
    if remote_order != razorpay_order_id:
        raise bad_request("ORDER_MISMATCH", "Provider payment does not belong to this order.")
    if remote_status == "captured":
        if remote_amount != expected_paise or remote_currency != payment.currency:
            payment.status = "PENDING"
            payment.notes = f"Amount mismatch flagged: provider {remote_amount} {remote_currency}, expected {expected_paise} INR"
            payment.provider_payment_id = None
            _notify_owners(db, "PAYMENT_MISMATCH", "Payment amount mismatch", f"Payment {payment.id} reported {remote_amount} {remote_currency}.", f"/payments?open={payment.id}")
            write_audit(db, None, "payment.mismatch", entity_type="payment", entity_id=payment.id, after={"provider_amount": remote_amount, "expected_amount": expected_paise})
            db.flush()
            return verify_result(db, payment, verified=False, status_override="MISMATCH", message="Payment amount did not match the order. The gym team has been notified.")
        payment = _apply_capture(
            db, payment, provider_payment_id=razorpay_payment_id, method=(remote.get("method") or "").upper() or "OTHER", signature_verified=True, simulated=False, actor=member
        )
        return verify_result(db, payment, verified=True, message="Payment verified. Membership updated.")
    if remote_status == "failed":
        payment.status = "FAILED"
        payment.failed_at = utcnow()
        db.flush()
        return verify_result(db, payment, verified=False, status_override="FAILED", message="The payment failed. No membership was activated.")
    if payment.status != "PENDING":
        payment.status = "PENDING"
        db.flush()
    return verify_result(db, payment, verified=False, status_override="PENDING", message="We're confirming your payment with the bank. This can take a moment.")


def simulate_payment(db: Session, member: User, payment_id: uuid.UUID, outcome: str) -> dict[str, Any]:
    settings = get_settings()
    if settings.is_production:
        raise not_found("Simulator is not available in production.")
    if outcome not in ("success", "failure", "pending"):
        raise unprocessable("INVALID_OUTCOME", "outcome must be success, failure or pending.")
    payment = _lock_payment(db, payment_id)
    if payment is None or payment.member_user_id != member.id:
        raise not_found("Payment not found.")
    if payment.provider != "SIMULATOR" or payment.purpose != "MEMBERSHIP":
        raise bad_request("INVALID_PROVIDER", "This payment cannot be simulated.")
    if payment.status == "CAPTURED":
        return verify_result(db, payment, verified=True, message="Payment already captured.", idempotent=True)
    if outcome == "success":
        pid = f"sim_pay_{uuid.uuid4().hex[:20]}"
        payment = _apply_capture(db, payment, provider_payment_id=pid, method="SIMULATOR", signature_verified=False, simulated=True, actor=member)
        return verify_result(db, payment, verified=True, message="Simulated payment recorded. Membership updated.")
    if outcome == "failure":
        payment.status = "FAILED"
        payment.failed_at = utcnow()
        db.flush()
        return verify_result(db, payment, verified=False, status_override="FAILED", message="Simulated payment failed. No membership was activated.")
    payment.status = "PENDING"
    db.flush()
    return verify_result(db, payment, verified=False, status_override="PENDING", message="Simulated payment is pending.")


# ---------------------------------------------------------------------------
# Webhooks
# ---------------------------------------------------------------------------


def process_razorpay_webhook(db: Session, raw_body: bytes, signature: str, event_id_header: str | None) -> dict[str, Any]:
    settings = get_settings()
    if not providers.razorpay_verify_webhook(settings, raw_body, signature or ""):
        raise AppError(401, "WEBHOOK_SIGNATURE_INVALID", "Invalid webhook signature.")
    try:
        body = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise bad_request("INVALID_PAYLOAD", "Webhook body is not valid JSON.") from exc
    event_type = body.get("event") or "unknown"
    event_id = event_id_header or body.get("event_id") or body.get("id") or hashlib.sha256(raw_body).hexdigest()
    existing = db.scalar(select(PaymentWebhookEvent).where(PaymentWebhookEvent.event_id == event_id))
    if existing is not None:
        return {"status": "duplicate", "event_id": event_id, "event_type": existing.event_type}

    event = PaymentWebhookEvent(provider="RAZORPAY", event_id=event_id, event_type=event_type, status="RECEIVED", payload=body)
    db.add(event)
    db.flush()
    result_status = "processed"
    try:
        if event_type in ("payment.captured", "order.paid"):
            entity = ((body.get("payload") or {}).get("payment") or {}).get("entity") or {}
            order_id = entity.get("order_id")
            remote_payment_id = entity.get("id")
            if not order_id or not remote_payment_id:
                result_status = "ignored"
            else:
                payment = db.scalar(select(Payment).where(Payment.provider_order_id == order_id).with_for_update())
                if payment is None or payment.provider != "RAZORPAY":
                    result_status = "ignored"
                else:
                    expected_paise = int((Decimal(payment.amount) * 100).to_integral_value())
                    if int(entity.get("amount", -1)) != expected_paise or entity.get("currency") != payment.currency:
                        event.status = "MISMATCH"
                        payment.notes = f"Webhook amount mismatch: {entity.get('amount')} {entity.get('currency')}"
                        _notify_owners(db, "PAYMENT_MISMATCH", "Webhook payment mismatch", f"Order {order_id} reported an unexpected amount.", f"/payments?open={payment.id}")
                        result_status = "mismatch"
                    elif payment.status == "CAPTURED":
                        result_status = "already_captured"
                    else:
                        _apply_capture(
                            db,
                            payment,
                            provider_payment_id=remote_payment_id,
                            method=(entity.get("method") or "").upper() or "OTHER",
                            signature_verified=True,
                            simulated=False,
                            actor=None,
                        )
        elif event_type == "payment.failed":
            entity = ((body.get("payload") or {}).get("payment") or {}).get("entity") or {}
            payment = db.scalar(select(Payment).where(Payment.provider_order_id == entity.get("order_id")).with_for_update())
            if payment is not None and payment.status not in ("CAPTURED", "REFUNDED", "PARTIALLY_REFUNDED"):
                payment.status = "FAILED"
                payment.failed_at = utcnow()
            else:
                result_status = "ignored"
        elif event_type == "payment.authorized":
            entity = ((body.get("payload") or {}).get("payment") or {}).get("entity") or {}
            payment = db.scalar(select(Payment).where(Payment.provider_order_id == entity.get("order_id")).with_for_update())
            if payment is not None and payment.status == "CREATED":
                payment.status = "PENDING"
        elif event_type.startswith("refund."):
            entity = ((body.get("payload") or {}).get("refund") or {}).get("entity") or {}
            refund = db.scalar(select(Refund).where(Refund.provider_refund_id == entity.get("id")).with_for_update())
            if refund is not None:
                remote_status = (entity.get("status") or "").lower()
                if event_type == "refund.processed" or remote_status == "processed":
                    refund.status = "PROCESSED"
                    refund.processed_at = refund.processed_at or utcnow()
                elif event_type == "refund.failed" or remote_status == "failed":
                    refund.status = "FAILED"
                else:
                    refund.status = "PROCESSING"
                _recompute_payment_refund_state(db, refund.payment_id)
            else:
                result_status = "ignored"
        else:
            result_status = "ignored"
    except AppError as exc:
        if exc.code == "DUPLICATE_PROVIDER_PAYMENT":
            result_status = "already_captured"
        else:
            raise
    if event.status == "RECEIVED":
        event.status = "PROCESSED" if result_status in ("processed", "already_captured", "ignored") else event.status
    event.processed_at = utcnow()
    db.flush()
    return {"status": result_status, "event_id": event_id, "event_type": event_type}


def _recompute_payment_refund_state(db: Session, payment_id: uuid.UUID) -> None:
    payment = db.get(Payment, payment_id)
    if payment is None:
        return
    processed = Decimal(
        db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.payment_id == payment_id, Refund.status == "PROCESSED")) or 0
    )
    if processed <= 0:
        return
    payment.status = "REFUNDED" if processed >= Decimal(payment.amount) else "PARTIALLY_REFUNDED"


# ---------------------------------------------------------------------------
# Owner: offline payments, activation, refunds, reconciliation
# ---------------------------------------------------------------------------


def record_offline_payment(
    db: Session,
    owner: User,
    *,
    member_user_id: uuid.UUID,
    plan_code: str,
    method: str,
    reference: str | None,
    paid_on: date,
    amount_override: Decimal | None,
    note: str | None,
    request_id: str | None = None,
    ip: str | None = None,
) -> tuple[Payment, Membership | None]:
    member = db.get(User, member_user_id)
    if member is None or member.role != "MEMBER":
        raise not_found("Member not found.")
    plan = db.scalar(select(Plan).where(Plan.code == plan_code.upper(), Plan.active.is_(True)))
    if plan is None:
        raise not_found("Plan not found or inactive.")
    if method not in ("CASH", "OTHER"):
        raise unprocessable("INVALID_METHOD", "Offline method must be CASH or OTHER.")
    if paid_on > ist_today():
        raise unprocessable("INVALID_DATE", "paid_on cannot be in the future.")
    for m in ms.member_memberships(db, member.id, lock=True):
        if ms.effective_status(m) == "SUSPENDED":
            raise conflict("MEMBERSHIP_SUSPENDED", "Resolve the membership suspension before recording a membership payment.")
    amount = Decimal(plan.price)
    if amount_override is not None:
        amount = Decimal(amount_override)
        if amount < 0 or amount > Decimal("100000"):
            raise unprocessable("INVALID_AMOUNT", "Amount is out of range.")
        if amount != Decimal(plan.price) and not (note and len(note.strip()) >= 3):
            raise unprocessable("NOTE_REQUIRED", "A note is required when overriding the plan price.")
    notes = "; ".join(x for x in [f"Offline {method}" + (f" ref {reference}" if reference else ""), f"paid_on {paid_on.isoformat()}", note or ""] if x)
    now = utcnow()
    captured_at = now if paid_on == ist_today() else datetime.combine(paid_on, time(12, 0, tzinfo=IST)).astimezone(UTC)
    payment = Payment(
        member_user_id=member.id,
        purpose="MEMBERSHIP",
        provider="OFFLINE",
        status="CREATED",
        amount=amount,
        currency="INR",
        plan_id=plan.id,
        plan_code=plan.code,
        plan_name=plan.name,
        plan_duration_days=plan.duration_days,
        provider_payment_id=f"offline_{uuid.uuid4().hex[:20]}",
        method=method,
        signature_verified=False,
        simulated=False,
        notes=notes,
        created_by_user_id=owner.id,
        captured_at=captured_at,
    )
    db.add(payment)
    db.flush()
    write_audit(
        db,
        owner,
        "payment.offline_recorded",
        entity_type="payment",
        entity_id=payment.id,
        reason=note or reference,
        after={"member_user_id": str(member.id), "plan_code": plan.code, "amount": f"{amount:.2f}", "method": method, "paid_on": paid_on.isoformat()},
        request_id=request_id,
        ip=ip,
    )
    _apply_capture(db, payment, provider_payment_id=payment.provider_payment_id or "", method=method, signature_verified=False, simulated=False, actor=owner)
    membership = db.get(Membership, payment.membership_id) if payment.membership_id else None
    if membership is not None:
        db.refresh(membership)
    return payment, membership


def activate_from_payment(db: Session, owner: User, payment: Payment, reason: str, *, request_id: str | None = None, ip: str | None = None) -> Membership:
    if not reason or len(reason.strip()) < 3:
        raise unprocessable("REASON_REQUIRED", "A reason is required.")
    if payment.purpose != "MEMBERSHIP" or payment.status != "CAPTURED" or payment.membership_id is not None:
        raise conflict("NOT_ACTIVATABLE", "This payment is not a captured, unlinked membership payment.")
    m = ms.activate_payment(db, payment, actor_id=owner.id, note=f"Activated by owner: {reason}")
    if m is None:
        raise conflict("MEMBERSHIP_SUSPENDED", "Resolve the suspension before activating this payment.")
    db.refresh(m)
    write_audit(db, owner, "payment.activated_membership", entity_type="payment", entity_id=payment.id, reason=reason, after={"membership_id": str(m.id)}, request_id=request_id, ip=ip)
    notify(db, payment.member_user_id, "MEMBERSHIP_ACTIVATED", "Membership activated", f"Your {m.plan_name} membership is active until {m.ends_on.strftime('%d %b %Y')}.", "/membership")
    return m


def refund_payment(db: Session, owner: User, payment_id: uuid.UUID, amount: Decimal, reason: str, *, request_id: str | None = None, ip: str | None = None) -> Refund:
    if not reason or len(reason.strip()) < 3:
        raise unprocessable("REASON_REQUIRED", "A reason is required.")
    payment = _lock_payment(db, payment_id)
    if payment is None:
        raise not_found("Payment not found.")
    if payment.status not in ("CAPTURED", "PARTIALLY_REFUNDED"):
        raise conflict("NOT_REFUNDABLE", f"Only captured payments can be refunded (currently {payment.status}).")
    already = _refunded_total(db, payment.id)
    refundable = Decimal(payment.amount) - already
    if amount <= 0 or amount > refundable:
        raise unprocessable("INVALID_REFUND_AMOUNT", f"Refund must be greater than 0 and at most {refundable:.2f}.")
    settings = get_settings()
    provider_refund_id: str | None = None
    status = "PROCESSED"
    now = utcnow()
    if payment.provider == "RAZORPAY" and payment.provider_payment_id:
        try:
            remote = providers.razorpay_create_refund(settings, payment.provider_payment_id, f"{amount:.2f}", notes={"reason": reason[:200]})
        except providers.RazorpayError as exc:
            raise service_unavailable("REFUND_PROVIDER_UNAVAILABLE", "The refund could not be submitted to Razorpay. Nothing was changed.") from exc
        provider_refund_id = remote.get("id")
        status = "PROCESSED" if (remote.get("status") or "").lower() == "processed" else "PROCESSING"
    else:
        provider_refund_id = f"refund_{uuid.uuid4().hex[:16]}"
    refund = Refund(payment_id=payment.id, amount=amount, status=status, provider_refund_id=provider_refund_id, reason=reason, actor_user_id=owner.id, processed_at=now if status == "PROCESSED" else None)
    before_status = payment.status
    db.add(refund)
    db.flush()
    _recompute_payment_refund_state(db, payment.id)
    write_audit(db, owner, "payment.refunded", entity_type="payment", entity_id=payment.id, reason=reason, before={"status": before_status}, after={"refund_id": str(refund.id), "amount": f"{amount:.2f}", "provider": payment.provider, "status": status}, request_id=request_id, ip=ip)
    notify(db, payment.member_user_id, "PAYMENT_REFUNDED", "Refund recorded", f"A refund of ₹{amount:.2f} has been recorded for your payment.", "/membership")
    return refund


def reconcile_payment(db: Session, owner: User, payment: Payment, *, request_id: str | None = None, ip: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    result: dict[str, Any] = {"payment_id": str(payment.id), "local_status": payment.status, "mismatch": False, "source": payment.provider}
    if payment.provider != "RAZORPAY" or not payment.provider_payment_id:
        result["message"] = "No gateway transaction to reconcile for offline or simulated payments."
        result["provider_status"] = payment.status
        write_audit(db, owner, "payment.reconciled", entity_type="payment", entity_id=payment.id, after=result, request_id=request_id, ip=ip)
        return result
    try:
        remote = providers.razorpay_fetch_payment(settings, payment.provider_payment_id)
    except providers.RazorpayError as exc:
        raise service_unavailable("PAYMENT_PROVIDER_UNAVAILABLE", "Could not reach Razorpay to reconcile this payment.") from exc
    remote_status = remote.get("status")
    expected_paise = int((Decimal(payment.amount) * 100).to_integral_value())
    result.update({"provider_status": remote_status, "provider_amount_paise": remote.get("amount"), "provider_currency": remote.get("currency")})
    if remote_status == "captured" and int(remote.get("amount", -1)) == expected_paise and remote.get("currency") == payment.currency and payment.status != "CAPTURED":
        locked = _lock_payment(db, payment.id)
        assert locked is not None
        _apply_capture(db, locked, provider_payment_id=payment.provider_payment_id, method=(remote.get("method") or "").upper() or "OTHER", signature_verified=True, simulated=False, actor=None)
        result["action"] = "captured_locally"
        result["local_status"] = "CAPTURED"
    elif payment.status == "CAPTURED" and remote_status != "captured":
        result["mismatch"] = True
        result["action"] = "flagged"
        _notify_owners(db, "PAYMENT_MISMATCH", "Reconciliation mismatch", f"Payment {payment.id} is captured locally but provider reports {remote_status}.", f"/payments?open={payment.id}")
    else:
        result["action"] = "none"
    write_audit(db, owner, "payment.reconciled", entity_type="payment", entity_id=payment.id, after=result, request_id=request_id, ip=ip)
    return result
