"""Cross-cutting domain helpers: settings, audit log, outbox, idempotency."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any

from rg_db.models import AuditLog, IdempotencyKey, OutboxEvent, SystemSetting, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import AppError, conflict
from .timeutil import ensure_utc, utcnow

DEFAULT_SETTINGS: dict[str, Any] = {
    "grace_days": 3,
    "qr_ttl_seconds": 60,
    "self_report_cutoff_hour": 20,
    "self_report_enabled": True,
    "crowd_min_weeks": 8,
    "crowd_min_records": 500,
    "merch_reservation_hours": 72,
    "member_idle_days": 30,
    "member_absolute_days": 90,
    "owner_idle_minutes": 120,
    "owner_absolute_hours": 8,
    "reauth_window_minutes": 10,
}


def get_setting(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(SystemSetting, key)
    if row is not None:
        value = row.value
        if isinstance(value, dict) and "value" in value:
            return value["value"]
        return value
    if key in DEFAULT_SETTINGS:
        return DEFAULT_SETTINGS[key]
    return default


def get_all_settings(db: Session) -> dict[str, Any]:
    merged = dict(DEFAULT_SETTINGS)
    for row in db.scalars(select(SystemSetting)).all():
        value = row.value
        merged[row.key] = value["value"] if isinstance(value, dict) and "value" in value else value
    return merged


def write_audit(
    db: Session,
    actor: User | None,
    action: str,
    *,
    entity_type: str | None = None,
    entity_id: str | uuid.UUID | None = None,
    reason: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> AuditLog:
    row = AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_role=actor.role if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=reason,
        before=_jsonable(before),
        after=_jsonable(after),
        request_id=request_id,
        ip=ip,
    )
    db.add(row)
    return row


def enqueue_outbox(db: Session, event_type: str, payload: dict[str, Any]) -> OutboxEvent:
    import os

    if os.environ.get("INLINE_OUTBOX") == "1":
        # Test convenience: processed immediately by the caller's session. Flush first so
        # the event handler can see rows the caller just added (e.g. alert deliveries).
        from .jobs import process_outbox_event

        db.flush()
        process_outbox_event(db, event_type, payload)
        return OutboxEvent(id=uuid.uuid4(), event_type=event_type, payload=payload, status="PROCESSED")
    row = OutboxEvent(event_type=event_type, payload=_jsonable(payload), status="PENDING", available_at=utcnow())
    db.add(row)
    db.flush()
    return row


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime,)):
        return ensure_utc(value).isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def request_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(_jsonable(payload), sort_keys=True).encode()).hexdigest()


def run_idempotent(
    db: Session,
    *,
    key: str | None,
    user_id: uuid.UUID,
    endpoint: str,
    payload: Any,
    handler: Callable[[], tuple[int, Any]],
) -> tuple[int, Any, bool]:
    """Execute handler once per (key, user, endpoint). Returns (status, body, replayed).

    Same key + different payload → 409 IDEMPOTENCY_CONFLICT.
    """
    if not key:
        raise AppError(400, "IDEMPOTENCY_KEY_REQUIRED", "An Idempotency-Key header is required for this action.")
    if len(key) > 120:
        raise AppError(400, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key is too long.")
    h = request_hash(payload)
    existing = db.get(IdempotencyKey, (key, user_id, endpoint))
    if existing is not None:
        if existing.request_hash != h:
            raise conflict("IDEMPOTENCY_CONFLICT", "This Idempotency-Key was already used with a different request.")
        return existing.response_status, existing.response_body, True
    status, body = handler()
    jb = _jsonable(body)
    db.add(
        IdempotencyKey(
            key=key,
            user_id=user_id,
            endpoint=endpoint,
            request_hash=h,
            response_status=status,
            response_body=jb if isinstance(jb, dict) else {"data": jb},
        )
    )
    return status, body, False


def money(value: Decimal | float | int | str | None) -> str | None:
    if value is None:
        return None
    return f"{Decimal(str(value)):.2f}"
