"""Emergency alert composition and delivery."""

from __future__ import annotations

import uuid
from typing import Any

from rg_db.models import (
    EmergencyAlert,
    EmergencyAlertDelivery,
    MemberProfile,
    NotificationDevice,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import providers
from ..common import enqueue_outbox, write_audit
from ..config import get_settings
from ..errors import conflict, not_found, unprocessable
from ..security import decrypt_value, derive_dev_fernet_key
from ..timeutil import ist_today, utcnow
from . import memberships as ms
from .billing import notify

SEVERITIES = ("INFO", "WARNING", "CRITICAL")
AUDIENCES = ("ALL_MEMBERS", "ACTIVE_MEMBERS")
CHANNELS = ("IN_APP", "PUSH", "WHATSAPP")


def _device_key() -> str:
    settings = get_settings()
    if settings.device_token_encryption_key:
        return settings.device_token_encryption_key
    return derive_dev_fernet_key(settings.session_secret)


def _target_members(db: Session, audience: str) -> list[tuple[User, MemberProfile]]:
    rows = db.execute(
        select(User, MemberProfile)
        .join(MemberProfile, MemberProfile.user_id == User.id)
        .where(User.role == "MEMBER", User.status == "ACTIVE")
        .order_by(User.created_at)
    ).all()
    if audience == "ALL_MEMBERS":
        return [(u, p) for u, p in rows]
    today = ist_today()
    out = []
    for u, p in rows:
        eligible, _, _ = ms.is_eligible(db, u.id, today)
        if eligible:
            out.append((u, p))
    return out


def estimate_recipients(db: Session, audience: str) -> dict[str, Any]:
    if audience not in AUDIENCES:
        raise unprocessable("INVALID_AUDIENCE", "audience must be ALL_MEMBERS or ACTIVE_MEMBERS.")
    targets = _target_members(db, audience)
    ids = [u.id for u, _ in targets]
    push_users = 0
    push_devices = 0
    if ids:
        device_rows = db.execute(
            select(NotificationDevice.user_id, func.count())
            .where(NotificationDevice.user_id.in_(ids), NotificationDevice.revoked_at.is_(None))
            .group_by(NotificationDevice.user_id)
        ).all()
        devices_by_user = {uid: int(c) for uid, c in device_rows}
        for u, p in targets:
            if p.push_opt_in and devices_by_user.get(u.id, 0) > 0:
                push_users += 1
                push_devices += devices_by_user[u.id]
    whatsapp = sum(1 for u, p in targets if p.whatsapp_opt_in and u.phone)
    return {
        "audience": audience,
        "total_members": len(targets),
        "in_app": len(targets),
        "push_users": push_users,
        "push_devices": push_devices,
        "whatsapp": whatsapp,
        "push_adapter": "fcm" if get_settings().fcm_project_id else "simulated",
        "whatsapp_adapter": "meta" if providers.whatsapp_configured(get_settings()) else "simulated",
    }


def create_alert(db: Session, owner: User, *, title: str, message: str, severity: str, audience: str, channels: list[str], request_id: str | None = None, ip: str | None = None) -> EmergencyAlert:
    title = (title or "").strip()
    message = (message or "").strip()
    severity = (severity or "").upper()
    audience = (audience or "").upper()
    channels = [c.upper() for c in channels or []]
    if not title or len(title) > 140:
        raise unprocessable("INVALID_TITLE", "Title is required and must be at most 140 characters.")
    if not message or len(message) > 1000:
        raise unprocessable("INVALID_MESSAGE", "Message is required and must be at most 1000 characters.")
    if severity not in SEVERITIES:
        raise unprocessable("INVALID_SEVERITY", "severity must be INFO, WARNING or CRITICAL.")
    if audience not in AUDIENCES:
        raise unprocessable("INVALID_AUDIENCE", "audience must be ALL_MEMBERS or ACTIVE_MEMBERS.")
    if not channels or any(c not in CHANNELS for c in channels):
        raise unprocessable("INVALID_CHANNELS", "channels must be a non-empty subset of IN_APP, PUSH, WHATSAPP.")
    channels = list(dict.fromkeys(channels))
    now = utcnow()
    alert = EmergencyAlert(title=title, message=message, severity=severity, audience=audience, channels=channels, status="QUEUED", created_by=owner.id)
    db.add(alert)
    db.flush()
    targets = _target_members(db, audience)
    ids = [u.id for u, _ in targets]
    devices_by_user: dict[uuid.UUID, int] = {}
    if ids:
        rows = db.execute(
            select(NotificationDevice.user_id, func.count())
            .where(NotificationDevice.user_id.in_(ids), NotificationDevice.revoked_at.is_(None))
            .group_by(NotificationDevice.user_id)
        ).all()
        devices_by_user = {uid: int(c) for uid, c in rows}
    delivery_count = 0
    for user, profile in targets:
        if "IN_APP" in channels:
            notify(db, user.id, "EMERGENCY_ALERT", title, message, "/notifications")
            db.add(EmergencyAlertDelivery(alert_id=alert.id, user_id=user.id, channel="IN_APP", status="SENT", sent_at=now, attempts=1))
            delivery_count += 1
        if "PUSH" in channels and profile.push_opt_in and devices_by_user.get(user.id, 0) > 0:
            db.add(EmergencyAlertDelivery(alert_id=alert.id, user_id=user.id, channel="PUSH", status="PENDING"))
            delivery_count += 1
        if "WHATSAPP" in channels and profile.whatsapp_opt_in and user.phone:
            db.add(EmergencyAlertDelivery(alert_id=alert.id, user_id=user.id, channel="WHATSAPP", status="PENDING"))
            delivery_count += 1
    if delivery_count == 0:
        alert.status = "FAILED"
    enqueue_outbox(db, "alert.deliver", {"alert_id": str(alert.id)})
    write_audit(
        db,
        owner,
        "alert.created",
        entity_type="emergency_alert",
        entity_id=alert.id,
        after={"title": title, "severity": severity, "audience": audience, "channels": channels, "deliveries": delivery_count},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return alert


def alert_counts(db: Session, alert_id: uuid.UUID) -> dict[str, Any]:
    rows = db.execute(
        select(EmergencyAlertDelivery.channel, EmergencyAlertDelivery.status, func.count())
        .where(EmergencyAlertDelivery.alert_id == alert_id)
        .group_by(EmergencyAlertDelivery.channel, EmergencyAlertDelivery.status)
    ).all()
    by_channel: dict[str, dict[str, int]] = {}
    totals: dict[str, int] = {"total": 0, "sent": 0, "failed": 0, "pending": 0, "skipped": 0}
    for channel, status, count in rows:
        c = int(count)
        ch = by_channel.setdefault(channel.lower(), {"sent": 0, "failed": 0, "pending": 0, "skipped": 0})
        key = status.lower()
        if key in ch:
            ch[key] += c
        totals["total"] += c
        if key == "delivered":
            key = "sent"
        if key in totals:
            totals[key] += c
    return {"by_channel": by_channel, **totals}


def deliver_alert(db: Session, alert_id: uuid.UUID) -> dict[str, Any]:
    alert = db.get(EmergencyAlert, alert_id)
    if alert is None or alert.status == "CANCELLED":
        return {"status": "skipped"}
    settings = get_settings()
    deliveries = db.execute(
        select(EmergencyAlertDelivery)
        .where(EmergencyAlertDelivery.alert_id == alert_id, EmergencyAlertDelivery.status == "PENDING")
        .with_for_update(skip_locked=True)
    ).scalars().all()
    if not deliveries:
        _finalize_alert(db, alert)
        return {"status": alert.status}
    alert.status = "SENDING"
    link = f"{settings.member_app_url.rstrip('/')}/notifications"
    for d in deliveries:
        user = db.get(User, d.user_id)
        if user is None:
            d.status = "SKIPPED"
            d.error = "Member not found"
            continue
        d.attempts += 1
        if d.channel == "PUSH":
            devices = db.scalars(select(NotificationDevice).where(NotificationDevice.user_id == user.id, NotificationDevice.revoked_at.is_(None))).all()
            if not devices:
                d.status = "SKIPPED"
                d.error = "No active push device"
                continue
            any_ok = False
            ok_ref: str | None = None
            last_err = None
            for dev in devices:
                try:
                    token = decrypt_value(dev.token_enc, _device_key())
                except Exception:
                    last_err = "Stored device token unreadable"
                    continue
                result = providers.send_push(settings, token, alert.title, alert.message, {"alert_id": str(alert.id), "url": link})
                if result.ok:
                    any_ok = True
                    ok_ref = result.provider_ref or ok_ref
                else:
                    last_err = result.error
            if any_ok:
                d.status = "SENT"
                d.sent_at = utcnow()
                d.error = None
                d.provider_ref = ok_ref[:200] if ok_ref else None
            elif d.attempts >= 3:
                d.status = "FAILED"
                d.error = (last_err or "Push delivery failed")[:500]
            else:
                d.error = (last_err or "Push delivery failed")[:500]
        elif d.channel == "WHATSAPP":
            profile = db.get(MemberProfile, user.id)
            if profile is None or not profile.whatsapp_opt_in or not user.phone:
                d.status = "SKIPPED"
                d.error = "Member has not opted in to WhatsApp"
                continue
            template = settings.whatsapp_emergency_template_name or "royal_gym_emergency_alert"
            result = providers.send_whatsapp_template(settings, user.phone, template, [user.full_name.split(" ")[0], alert.title, alert.message, link])
            if result.ok:
                d.status = "SENT"
                d.sent_at = utcnow()
                d.error = None
                d.provider_ref = result.provider_ref
            elif d.attempts >= 3:
                d.status = "FAILED"
                d.error = (result.error or "WhatsApp delivery failed")[:500]
            else:
                d.error = (result.error or "WhatsApp delivery failed")[:500]
        else:
            d.status = "SENT"
            d.sent_at = utcnow()
    db.flush()
    _finalize_alert(db, alert)
    return {"status": alert.status}


def _finalize_alert(db: Session, alert: EmergencyAlert) -> None:
    rows = db.execute(select(EmergencyAlertDelivery.status, func.count()).where(EmergencyAlertDelivery.alert_id == alert.id).group_by(EmergencyAlertDelivery.status)).all()
    counts = {status: int(c) for status, c in rows}
    pending = counts.get("PENDING", 0)
    failed = counts.get("FAILED", 0)
    sent = counts.get("SENT", 0) + counts.get("DELIVERED", 0)
    if pending > 0:
        alert.status = "QUEUED" if alert.status == "QUEUED" else "SENDING"
    elif (sent == 0 and failed == 0) or (failed > 0 and sent == 0):
        alert.status = "FAILED"
    elif failed > 0:
        alert.status = "PARTIAL"
    else:
        alert.status = "SENT"
    alert.updated_at = utcnow()


def retry_failed(db: Session, owner: User, alert_id: uuid.UUID, request_id: str | None = None, ip: str | None = None) -> EmergencyAlert:
    alert = db.get(EmergencyAlert, alert_id)
    if alert is None:
        raise not_found("Alert not found.")
    if alert.status == "CANCELLED":
        raise conflict("ALERT_CANCELLED", "A cancelled alert cannot be retried.")
    rows = db.scalars(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.alert_id == alert.id, EmergencyAlertDelivery.status == "FAILED")).all()
    if not rows:
        raise conflict("NO_FAILED_DELIVERIES", "There are no failed deliveries to retry.")
    for d in rows:
        d.status = "PENDING"
        d.attempts = 0
        d.error = None
    alert.status = "QUEUED"
    alert.updated_at = utcnow()
    enqueue_outbox(db, "alert.deliver", {"alert_id": str(alert.id)})
    write_audit(db, owner, "alert.retry_failed", entity_type="emergency_alert", entity_id=alert.id, after={"retried": len(rows), "deliveries": [str(d.id) for d in rows]}, request_id=request_id, ip=ip)
    return alert


def cancel_alert(db: Session, owner: User, alert_id: uuid.UUID, reason: str, request_id: str | None = None, ip: str | None = None) -> EmergencyAlert:
    alert = db.get(EmergencyAlert, alert_id)
    if alert is None:
        raise not_found("Alert not found.")
    if alert.status == "CANCELLED":
        return alert
    pending = db.scalars(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.alert_id == alert.id, EmergencyAlertDelivery.status == "PENDING")).all()
    for d in pending:
        d.status = "SKIPPED"
        d.error = "Alert cancelled before delivery"
    alert.status = "CANCELLED"
    alert.updated_at = utcnow()
    write_audit(db, owner, "alert.cancelled", entity_type="emergency_alert", entity_id=alert.id, reason=reason, after={"cancelled_pending": len(pending)}, request_id=request_id, ip=ip)
    return alert
