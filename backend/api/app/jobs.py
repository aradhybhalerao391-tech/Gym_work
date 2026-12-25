"""Background jobs: transactional outbox dispatcher and scheduled maintenance.

In this single-process deployment the jobs run from an in-process asyncio
scheduler started by the FastAPI lifespan (see `scheduler.py`). Every handler is
idempotent and can also be invoked manually (tests, CLI, cron).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from rg_db.models import (
    Membership,
    MerchOrder,
    MerchOrderItem,
    Notification,
    OtpChallenge,
    OutboxEvent,
    ProductVariant,
    Role,
    StockMovement,
    User,
)
from rg_db.models import Session as AuthSession
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .common import get_setting
from .services import alerts as alert_service
from .services import billing
from .services import memberships as ms
from .timeutil import ist_today, to_ist, utcnow

log = logging.getLogger("royal_gym.jobs")


def notify_once(db: Session, user_id, type_: str, title: str, body: str, link: str | None) -> Notification | None:
    existing = db.scalar(
        select(Notification.id).where(Notification.user_id == user_id, Notification.type == type_, Notification.link == link)
    )
    if existing is not None:
        return None
    return billing.notify(db, user_id, type_, title, body, link)


def _notify_owners_once(db: Session, type_: str, title: str, body: str, link: str) -> None:
    owners = db.scalars(select(User).where(User.role.in_((Role.OWNER.value, Role.SUPER_ADMIN.value)), User.status == "ACTIVE")).all()
    for o in owners:
        notify_once(db, o.id, type_, title, body, link)


# ---------------------------------------------------------------------------
# Outbox
# ---------------------------------------------------------------------------


def process_outbox_event(db: Session, event_type: str, payload: dict[str, Any]) -> None:
    if event_type == "alert.deliver":
        alert_id = payload.get("alert_id")
        if alert_id:
            import uuid as _uuid

            alert_service.deliver_alert(db, _uuid.UUID(str(alert_id)))
        return
    log.info("Outbox event %s has no handler; marking processed", event_type)


def dispatch_outbox(db: Session, limit: int = 50) -> int:
    now = utcnow()
    rows = db.execute(
        select(OutboxEvent)
        .where(OutboxEvent.status == "PENDING", OutboxEvent.available_at <= now)
        .order_by(OutboxEvent.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).scalars().all()
    processed = 0
    for row in rows:
        row.status = "PROCESSING"
        row.attempts += 1
        try:
            with db.begin_nested():
                process_outbox_event(db, row.event_type, row.payload or {})
            row.status = "PROCESSED"
            row.processed_at = utcnow()
            row.last_error = None
            processed += 1
        except Exception as exc:  # keep going; record error and retry with backoff
            row.last_error = str(exc)[:1000]
            if row.attempts >= 5:
                row.status = "DEAD"
            else:
                row.status = "PENDING"
                row.available_at = utcnow() + timedelta(seconds=30 * (2 ** (row.attempts - 1)))
            log.warning("Outbox %s failed (attempt %s): %s", row.id, row.attempts, exc)
    db.flush()
    return processed


# ---------------------------------------------------------------------------
# Membership status refresh + reminders
# ---------------------------------------------------------------------------


def refresh_all_memberships(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    today = ist_today(now)
    promoted = 0
    expired = 0
    member_ids = db.scalars(select(User.id).where(User.role == "MEMBER")).all()
    for mid in member_ids:
        before = {m.id: m.status for m in ms.member_memberships(db, mid)}
        ms.sync_member_statuses(db, mid, today)
        for m in ms.member_memberships(db, mid):
            prev = before.get(m.id)
            if prev == "SCHEDULED" and m.status == "ACTIVE":
                promoted += 1
                notify_once(db, mid, "MEMBERSHIP_STARTED", "Membership active", f"Your {m.plan_name} membership is active until {m.ends_on.strftime('%d %b %Y')}.", f"/membership?started={m.ends_on}")
            if prev in ("ACTIVE", "SUSPENDED") and m.status == "EXPIRED":
                expired += 1
                notify_once(db, mid, "MEMBERSHIP_EXPIRED", "Membership expired", f"Your {m.plan_name} membership ended on {m.ends_on.strftime('%d %b %Y')}. Renew to keep training.", f"/membership?expired={m.ends_on}")
    return {"promoted": promoted, "expired": expired}


def send_membership_reminders(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    today = ist_today(now)
    grace_days = int(get_setting(db, "grace_days", 3))
    sent_member = 0
    sent_owner = 0
    rows = db.scalars(select(Membership).where(Membership.status.in_(("ACTIVE", "EXPIRED", "SUSPENDED")))).all()
    seen_members: set = set()
    for m in rows:
        eff = ms.effective_status(m, today)
        if eff == "ACTIVE":
            delta = (m.ends_on - today).days
            if delta in (7, 3, 1):
                link = f"/membership?reminder={delta}&ends={m.ends_on}"
                title = "Membership expires today" if delta == 0 else f"Membership expires in {delta} day{'s' if delta != 1 else ''}"
                body = f"Your {m.plan_name} membership ends on {m.ends_on.strftime('%d %b %Y')}. Renew early to keep your streak going."
                if notify_once(db, m.member_user_id, "MEMBERSHIP_EXPIRING", title, body, link) is not None:
                    sent_member += 1
        elif eff == "EXPIRED":
            days_since = (today - m.ends_on).days
            if 1 <= days_since <= 7:
                link = f"/membership?expired_on={m.ends_on}&day={today}"
                if notify_once(db, m.member_user_id, "MEMBERSHIP_EXPIRED_REMINDER", "Your membership has expired", f"Your {m.plan_name} membership ended on {m.ends_on.strftime('%d %b %Y')}. Renew to continue training.", link) is not None:
                    sent_member += 1
            if days_since > grace_days and m.member_user_id not in seen_members:
                seen_members.add(m.member_user_id)
                member = db.get(User, m.member_user_id)
                link = f"/members?grace={m.member_user_id}&ends={m.ends_on}"
                if member is not None:
                    _notify_owners_once(db, "MEMBERSHIP_GRACE_EXCEEDED", "Membership expired past grace period", f"{member.full_name} has been expired since {m.ends_on.strftime('%d %b %Y')} (grace {grace_days} days).", link)
                    sent_owner += 1
    db.flush()
    return {"member_reminders": sent_member, "owner_alerts": sent_owner}


# ---------------------------------------------------------------------------
# Merchandise reservation expiry
# ---------------------------------------------------------------------------


def release_order_reservation(db: Session, order: MerchOrder, *, new_status: str, reason: str, actor_id=None, note: str | None = None) -> None:
    for item in db.scalars(select(MerchOrderItem).where(MerchOrderItem.order_id == order.id)).all():
        variant = db.execute(select(ProductVariant).where(ProductVariant.id == item.variant_id).with_for_update()).scalar_one()
        variant.stock_reserved = max(variant.stock_reserved - item.quantity, 0)
        db.add(
            StockMovement(
                variant_id=variant.id,
                delta_on_hand=0,
                delta_reserved=-item.quantity,
                reason=reason,
                reference_type="MERCH_ORDER",
                reference_id=str(order.id),
                note=note or f"Order {order.order_number}",
                actor_user_id=actor_id,
            )
        )
    order.status = new_status
    order.updated_at = utcnow()
    db.flush()


def expire_merch_reservations(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    rows = db.scalars(select(MerchOrder).where(MerchOrder.status == "RESERVED", MerchOrder.reserved_until < now)).all()
    for o in rows:
        release_order_reservation(db, o, new_status="EXPIRED", reason="RELEASE", note="Reservation expired")
        billing.notify(db, o.member_user_id, "ORDER_EXPIRED", "Reservation expired", f"Order {o.order_number} was released because it was not collected in time.", "/merchandise/orders")
    return len(rows)


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------


def cleanup(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    old_sessions = db.execute(
        delete(AuthSession).where(
            AuthSession.absolute_expires_at < now - timedelta(days=1),
        )
    ).rowcount or 0
    old_otps = db.execute(delete(OtpChallenge).where(OtpChallenge.expires_at < now - timedelta(days=1))).rowcount or 0
    return {"sessions_deleted": int(old_sessions), "otp_challenges_deleted": int(old_otps)}


def run_maintenance(db: Session, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    result: dict[str, Any] = {}
    result["memberships"] = refresh_all_memberships(db, now)
    from .services import attendance as attendance_service

    result["prompts_created"] = attendance_service.ensure_self_report_prompts(db, now)
    result["reservations_expired"] = expire_merch_reservations(db, now)
    result["reminders"] = send_membership_reminders(db, now)
    result["cleanup"] = cleanup(db, now)
    return result


def ist_hour(now: datetime) -> int:
    return to_ist(now).hour
