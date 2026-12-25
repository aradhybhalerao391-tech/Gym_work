"""Membership domain service: effective status, capture activation, lifecycle actions."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from rg_db.models import (
    Membership,
    MembershipEvent,
    MembershipStatus,
    Payment,
    Plan,
    User,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import write_audit
from ..errors import AppError, conflict, not_found, unprocessable
from ..timeutil import ist_today, membership_end, utcnow

NON_CANCELLED = ("SCHEDULED", "ACTIVE", "SUSPENDED", "EXPIRED")


def effective_status(m: Membership, today: date | None = None) -> str:
    today = today or ist_today()
    if m.status == MembershipStatus.CANCELLED.value:
        return "CANCELLED"
    if m.status == MembershipStatus.SUSPENDED.value:
        return "SUSPENDED" if m.ends_on >= today else "EXPIRED"
    if today < m.starts_on:
        return "SCHEDULED"
    if today > m.ends_on:
        return "EXPIRED"
    return "ACTIVE"


def member_memberships(db: Session, member_id: uuid.UUID, *, lock: bool = False) -> list[Membership]:
    stmt = select(Membership).where(Membership.member_user_id == member_id).order_by(Membership.starts_on, Membership.created_at)
    if lock:
        stmt = stmt.with_for_update()
    return list(db.scalars(stmt).all())


def _event(db: Session, m: Membership, type_: str, *, actor_id: uuid.UUID | None = None, note: str | None = None) -> MembershipEvent:
    ev = MembershipEvent(membership_id=m.id, type=type_, actor_user_id=actor_id, note=note)
    db.add(ev)
    return ev


def sync_member_statuses(db: Session, member_id: uuid.UUID, today: date | None = None) -> None:
    """Promote due SCHEDULED memberships and expire stale ACTIVE/SUSPENDED rows.

    Access checks never depend on this job having run; it only keeps stored
    statuses and indexes accurate.
    """
    today = today or ist_today()
    rows = member_memberships(db, member_id, lock=True)
    now = utcnow()
    # 1. expire stale rows
    active_covering = None
    for m in rows:
        if m.status in ("ACTIVE", "SUSPENDED") and m.ends_on < today:
            m.status = MembershipStatus.EXPIRED.value
            m.updated_at = now
            _event(db, m, "EXPIRED", note="Period ended")
        elif m.status == "SCHEDULED" and m.ends_on < today:
            m.status = MembershipStatus.EXPIRED.value
            m.updated_at = now
            _event(db, m, "EXPIRED", note="Scheduled period passed")
        elif m.status == "ACTIVE" and m.starts_on <= today <= m.ends_on:
            active_covering = m
    # 2. promote the earliest due SCHEDULED membership if no ACTIVE covers today
    due = sorted(
        [m for m in rows if m.status == "SCHEDULED" and m.starts_on <= today <= m.ends_on],
        key=lambda m: m.starts_on,
    )
    if due and active_covering is None:
        m = due[0]
        m.status = MembershipStatus.ACTIVE.value
        m.updated_at = now
        _event(db, m, "ACTIVATED", note="Scheduled period started")
    elif due and active_covering is not None:
        # Overlap should be impossible by constraint; expire the conflicting scheduled row defensively.
        for m in due:
            if m.id != active_covering.id:
                m.status = MembershipStatus.EXPIRED.value
                m.updated_at = now
    db.flush()


def summary(db: Session, member_id: uuid.UUID, today: date | None = None) -> dict[str, Any]:
    today = today or ist_today()
    rows = member_memberships(db, member_id)
    current: Membership | None = None
    scheduled: Membership | None = None
    history = []
    for m in sorted(rows, key=lambda r: (r.starts_on, r.created_at), reverse=True):
        eff = effective_status(m, today)
        history.append((m, eff))
        if (eff == "ACTIVE" and current is None) or (eff == "SUSPENDED" and current is None):
            current = m
        elif eff == "SCHEDULED" and scheduled is None:
            scheduled = m
    if current is None:
        # most recent expired row is surfaced as current state for messaging
        expired = [m for m, eff in history if eff == "EXPIRED"]
        if expired:
            current = expired[0]
    return {
        "current": current,
        "current_status": effective_status(current, today) if current else None,
        "scheduled": scheduled,
        "history": history,
        "today": today,
    }


def is_eligible(db: Session, member_id: uuid.UUID, today: date | None = None) -> tuple[bool, Membership | None, str]:
    """Returns (eligible, membership, effective_status)."""
    today = today or ist_today()
    for m in member_memberships(db, member_id):
        eff = effective_status(m, today)
        if eff == "ACTIVE":
            return True, m, eff
        if eff == "SUSPENDED":
            return False, m, eff
    return False, None, "NONE"


def _start_for_new_period(rows: list[Membership], today: date) -> date:
    current_ends = [m.ends_on for m in rows if m.status != "CANCELLED" and m.ends_on >= today]
    if current_ends:
        return max(current_ends) + timedelta(days=1)
    return today


def activate_payment(db: Session, payment: Payment, *, actor_id: uuid.UUID | None = None, note: str | None = None) -> Membership | None:
    """Create (or link) the membership for a captured membership payment.

    Returns None when the member's membership is SUSPENDED for today: the payment
    stays CAPTURED but unlinked, and the owner must activate it explicitly.
    Must be called inside the same transaction that marks the payment CAPTURED.
    """
    if payment.purpose != "MEMBERSHIP":
        return None
    if payment.membership_id is not None:
        return db.get(Membership, payment.membership_id)
    member_id = payment.member_user_id
    today = ist_today()
    sync_member_statuses(db, member_id, today)
    rows = member_memberships(db, member_id, lock=True)

    for m in rows:
        if effective_status(m, today) == "SUSPENDED":
            return None

    start = _start_for_new_period(rows, today)
    duration = int(payment.plan_duration_days or 30)
    end = membership_end(start, duration)
    status = "ACTIVE" if start <= today else "SCHEDULED"
    prior = [m for m in rows if m.status != "CANCELLED"]
    source = "OFFLINE_PAYMENT" if payment.provider == "OFFLINE" else "ONLINE_PAYMENT"
    m = Membership(
        member_user_id=member_id,
        plan_id=payment.plan_id or uuid.uuid4(),
        plan_code=payment.plan_code or "CUSTOM",
        plan_name=payment.plan_name or "Membership",
        price=Decimal(payment.amount),
        duration_days=duration,
        starts_on=start,
        ends_on=end,
        status=status,
        source=source,
    )
    db.add(m)
    db.flush()
    payment.membership_id = m.id
    if payment.status != "CAPTURED":
        payment.status = "CAPTURED"
        payment.captured_at = payment.captured_at or utcnow()
    _event(db, m, "RENEWED" if prior else "ACTIVATED", actor_id=actor_id, note=note or f"Payment {payment.id}")
    return m


def grant_membership_from_payment(db: Session, payment: Payment, *, actor_id: uuid.UUID | None = None, note: str | None = None) -> Membership:
    m = activate_payment(db, payment, actor_id=actor_id, note=note)
    if m is None:
        raise conflict("MEMBERSHIP_SUSPENDED", "Resolve the suspension before activating this payment.")
    db.flush()
    return m


def extend_membership(db: Session, owner: User, membership: Membership, days: int, reason: str, *, request_id: str | None = None, ip: str | None = None) -> Membership:
    if days < 1 or days > 365:
        raise unprocessable("INVALID_DAYS", "Extension must be between 1 and 365 days.")
    if not reason or len(reason.strip()) < 3:
        raise unprocessable("REASON_REQUIRED", "A reason is required.")
    if membership.status in ("CANCELLED",):
        raise conflict("MEMBERSHIP_CANCELLED", "A cancelled membership cannot be extended.")
    today = ist_today()
    new_end = membership.ends_on + timedelta(days=days)
    others = [m for m in member_memberships(db, membership.member_user_id, lock=True) if m.id != membership.id and m.status != "CANCELLED"]
    for o in others:
        if o.starts_on <= new_end and membership.starts_on <= o.ends_on:
            raise conflict("EXTENSION_OVERLAP", "Extension would overlap another membership period.", {"overlaps_until": o.starts_on.isoformat()})
    before = {"ends_on": membership.ends_on.isoformat()}
    membership.ends_on = new_end
    if membership.status == "EXPIRED" and new_end >= today:
        membership.status = "ACTIVE" if membership.starts_on <= today else "SCHEDULED"
    membership.updated_at = utcnow()
    _event(db, membership, "EXTENDED", actor_id=owner.id, note=f"{reason} (+{days} days)")
    write_audit(
        db,
        owner,
        "membership.extended",
        entity_type="membership",
        entity_id=membership.id,
        reason=reason,
        before=before,
        after={"ends_on": new_end.isoformat(), "days": days},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return membership


def suspend_membership(db: Session, owner: User, membership: Membership, reason: str, *, request_id: str | None = None, ip: str | None = None) -> Membership:
    if not reason or len(reason.strip()) < 3:
        raise unprocessable("REASON_REQUIRED", "A reason is required.")
    eff = effective_status(membership)
    if eff not in ("ACTIVE", "SCHEDULED"):
        raise conflict("INVALID_STATE", f"Only an active or scheduled membership can be suspended (currently {eff}).")
    before = {"status": membership.status}
    membership.status = "SUSPENDED"
    membership.updated_at = utcnow()
    _event(db, membership, "SUSPENDED", actor_id=owner.id, note=reason)
    write_audit(db, owner, "membership.suspended", entity_type="membership", entity_id=membership.id, reason=reason, before=before, after={"status": "SUSPENDED"}, request_id=request_id, ip=ip)
    db.flush()
    return membership


def resume_membership(db: Session, owner: User, membership: Membership, reason: str, *, request_id: str | None = None, ip: str | None = None) -> Membership:
    if not reason or len(reason.strip()) < 3:
        raise unprocessable("REASON_REQUIRED", "A reason is required.")
    if membership.status != "SUSPENDED":
        raise conflict("INVALID_STATE", "Membership is not suspended.")
    today = ist_today()
    before = {"status": membership.status}
    if membership.ends_on < today:
        membership.status = "EXPIRED"
    elif membership.starts_on > today:
        membership.status = "SCHEDULED"
    else:
        membership.status = "ACTIVE"
    membership.updated_at = utcnow()
    _event(db, membership, "RESUMED", actor_id=owner.id, note=reason)
    write_audit(db, owner, "membership.resumed", entity_type="membership", entity_id=membership.id, reason=reason, before=before, after={"status": membership.status}, request_id=request_id, ip=ip)
    db.flush()
    return membership


def cancel_membership(db: Session, owner: User, membership: Membership, reason: str, *, request_id: str | None = None, ip: str | None = None) -> Membership:
    if not reason or len(reason.strip()) < 3:
        raise unprocessable("REASON_REQUIRED", "A reason is required.")
    if membership.status == "CANCELLED":
        raise conflict("INVALID_STATE", "Membership is already cancelled.")
    before = {"status": membership.status, "ends_on": membership.ends_on.isoformat()}
    membership.status = "CANCELLED"
    membership.updated_at = utcnow()
    _event(db, membership, "CANCELLED", actor_id=owner.id, note=reason)
    write_audit(db, owner, "membership.cancelled", entity_type="membership", entity_id=membership.id, reason=reason, before=before, after={"status": "CANCELLED"}, request_id=request_id, ip=ip)
    db.flush()
    return membership


def renewal_quote(db: Session, member_id: uuid.UUID, today: date | None = None) -> dict[str, Any]:
    """Server-computed period start/end for each active plan for this member."""
    today = today or ist_today()
    sync_member_statuses(db, member_id, today)
    rows = member_memberships(db, member_id)
    suspended = any(effective_status(m, today) == "SUSPENDED" for m in rows)
    start = _start_for_new_period(rows, today)
    plans = list(db.scalars(select(Plan).where(Plan.active.is_(True)).order_by(Plan.sort_order)).all())
    options = []
    for p in plans:
        options.append(
            {
                "plan": {
                    "id": str(p.id),
                    "code": p.code,
                    "name": p.name,
                    "price": f"{p.price:.2f}",
                    "duration_days": p.duration_days,
                },
                "starts_on": start.isoformat(),
                "ends_on": membership_end(start, p.duration_days).isoformat(),
                "early_renewal": start > today,
            }
        )
    return {"renewal_blocked": suspended, "blocked_reason": "Membership suspended" if suspended else None, "starts_on": start.isoformat(), "options": options}


def today_iso() -> str:
    return ist_today().isoformat()


def get_membership_or_404(db: Session, membership_id: uuid.UUID) -> Membership:
    m = db.get(Membership, membership_id)
    if m is None:
        raise not_found("Membership not found.")
    return m


def assert_owned(m: Membership, member_id: uuid.UUID) -> None:
    if m.member_user_id != member_id:
        raise AppError(404, "NOT_FOUND", "Membership not found.")
