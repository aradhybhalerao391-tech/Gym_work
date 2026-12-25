"""Shared ORM factories and HTTP helpers for the ROYAL GYM API integration tests.

The helper API intentionally stays small and explicit: factories write directly
through SQLAlchemy (committing so DB constraints surface immediately), while
the HTTP wrappers add Origin/CSRF headers the way the two browser apps do.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pyotp
from app import providers
from app.config import get_settings
from app.security import (
    derive_dev_fernet_key,
    encrypt_value,
    hash_password,
    new_totp_secret,
    normalize_phone,
)
from app.timeutil import ist_today, utcnow
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

API = "/api/v1"
MEMBER_ORIGIN = "http://localhost:3000"
OWNER_ORIGIN = "http://localhost:3001"
FIXED_OTP = "135790"
OWNER_PASSWORD = "OwnerPass!2026"

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


# ---------------------------------------------------------------------------
# Generic HTTP helpers
# ---------------------------------------------------------------------------


def _merge_headers(explicit: dict[str, str] | None, defaults: dict[str, str]) -> dict[str, str]:
    merged: dict[str, str] = dict(explicit or {})
    present = {k.lower() for k in merged}
    for key, value in defaults.items():
        if value is not None and key.lower() not in present:
            merged[key] = value
    return merged


def _request(
    client: TestClient,
    method: str,
    path: str,
    *,
    origin: str,
    csrf_cookie: str,
    **kwargs: Any,
):
    headers = kwargs.pop("headers", None)
    defaults: dict[str, str] = {"Origin": origin}
    if method.upper() not in SAFE_METHODS:
        token = client.cookies.get(csrf_cookie)
        if token:
            defaults["X-CSRF-Token"] = token
    merged = _merge_headers(headers, defaults)
    return client.request(method, path, headers=merged, **kwargs)


def mget(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "GET", path, origin=MEMBER_ORIGIN, csrf_cookie="rg_member_csrf", **kwargs)


def mpost(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "POST", path, origin=MEMBER_ORIGIN, csrf_cookie="rg_member_csrf", **kwargs)


def mpatch(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "PATCH", path, origin=MEMBER_ORIGIN, csrf_cookie="rg_member_csrf", **kwargs)


def mdelete(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "DELETE", path, origin=MEMBER_ORIGIN, csrf_cookie="rg_member_csrf", **kwargs)


def oget(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "GET", path, origin=OWNER_ORIGIN, csrf_cookie="rg_owner_csrf", **kwargs)


def opost(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "POST", path, origin=OWNER_ORIGIN, csrf_cookie="rg_owner_csrf", **kwargs)


def opatch(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "PATCH", path, origin=OWNER_ORIGIN, csrf_cookie="rg_owner_csrf", **kwargs)


def odelete(client: TestClient, path: str, **kwargs: Any):
    return _request(client, "DELETE", path, origin=OWNER_ORIGIN, csrf_cookie="rg_owner_csrf", **kwargs)


# ---------------------------------------------------------------------------
# Assertions / queries
# ---------------------------------------------------------------------------


def assert_error(resp, status: int, code: str) -> dict[str, Any]:
    assert resp.status_code == status, f"expected {status}, got {resp.status_code}: {resp.text[:800]}"
    body = resp.json()
    assert "error" in body, f"missing error envelope: {body}"
    error = body["error"]
    assert error["code"] == code, f"expected error {code}, got {error}"
    return error


def count(db: Session, model, *filters: Any) -> int:
    stmt = select(func.count()).select_from(model)
    if filters:
        stmt = stmt.where(*filters)
    value = db.scalar(stmt)
    return int(value or 0)


def audit_actions(db: Session, action: str | None = None):
    from rg_db.models import AuditLog

    stmt = select(AuditLog)
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    return list(db.scalars(stmt).all())


def outbox_events(db: Session):
    from rg_db.models import OutboxEvent

    stmt = select(OutboxEvent).order_by(OutboxEvent.created_at.asc(), OutboxEvent.id.asc())
    return list(db.scalars(stmt).all())


def get_plan(db: Session, code: str):
    from rg_db.models import Plan

    plan = db.scalar(select(Plan).where(Plan.code == code))
    assert plan is not None, f"plan {code} missing"
    return plan


# ---------------------------------------------------------------------------
# Auth flows over HTTP
# ---------------------------------------------------------------------------


def new_phone() -> str:
    """Random valid 10-digit Indian mobile number (no +91 prefix)."""
    return "9" + f"{secrets.randbelow(10**9):09d}"


def member_otp_request(client: TestClient, phone: str, name: str | None = None):
    payload: dict[str, Any] = {"phone": phone}
    if name is not None:
        payload["full_name"] = name
    return client.post(
        f"{API}/auth/member/otp/request",
        json=payload,
        headers={"Origin": MEMBER_ORIGIN},
    )


def member_login(client: TestClient, phone: str | None = None, full_name: str = "Test Member") -> dict[str, Any]:
    phone = phone or new_phone()
    requested = member_otp_request(client, phone, full_name)
    assert requested.status_code == 202, requested.text
    verified = client.post(
        f"{API}/auth/member/otp/verify",
        json={"phone": phone, "code": FIXED_OTP},
        headers={"Origin": MEMBER_ORIGIN},
    )
    assert verified.status_code == 200, verified.text
    return verified.json()["user"]


def owner_login(client: TestClient, owner, secret: str):
    first = client.post(
        f"{API}/auth/owner/login",
        json={"email": owner.email, "password": OWNER_PASSWORD},
        headers={"Origin": OWNER_ORIGIN},
    )
    assert first.status_code == 200, first.text
    code = pyotp.TOTP(secret).now()
    done = client.post(
        f"{API}/auth/owner/login/totp",
        json={"challenge_token": first.json()["challenge_token"], "code": code},
        headers={"Origin": OWNER_ORIGIN},
    )
    assert done.status_code == 200, done.text
    return done


def owner_reauth(client: TestClient, owner, secret: str):
    step = int(time.time()) // 30
    code = pyotp.TOTP(secret).at((step + 1) * 30)
    return opost(
        client,
        f"{API}/auth/owner/reauth",
        json={"password": OWNER_PASSWORD, "code": code},
    )


# ---------------------------------------------------------------------------
# ORM factories
# ---------------------------------------------------------------------------


def _totp_key(settings) -> str:
    if settings.owner_totp_encryption_key:
        return settings.owner_totp_encryption_key
    return derive_dev_fernet_key("owner-totp:" + settings.session_secret)


def make_owner(db: Session, role: str = "SUPER_ADMIN", *, enrolled: bool = True):
    from rg_db.models import User

    settings = get_settings()
    secret = new_totp_secret()
    owner = User(
        full_name="Royal Gym Owner",
        email=f"owner-{uuid.uuid4().hex[:12]}@royalgym.local",
        phone=None,
        role=role,
        status="ACTIVE",
        password_hash=hash_password(OWNER_PASSWORD),
        totp_secret_enc=encrypt_value(secret, _totp_key(settings)),
        totp_enrolled_at=utcnow() if enrolled else None,
    )
    db.add(owner)
    db.commit()
    return owner, secret


def make_member(
    db: Session,
    full_name: str = "Test Member",
    phone: str | None = None,
    profile: dict[str, Any] | None = None,
):
    from rg_db.models import MemberProfile, User

    raw_phone = phone or new_phone()
    normalized = normalize_phone(raw_phone)
    member = User(
        full_name=full_name,
        phone=normalized,
        role="MEMBER",
        status="ACTIVE",
    )
    db.add(member)
    db.flush()
    profile_row = MemberProfile(user_id=member.id, **(profile or {}))
    db.add(profile_row)
    db.commit()
    return member


def make_membership(
    db: Session,
    member,
    *,
    starts_on: date | None = None,
    ends_on: date | None = None,
    status: str = "ACTIVE",
    source: str = "MANUAL",
):
    from rg_db.models import Membership

    plan = get_plan(db, "MONTHLY")
    start = starts_on or ist_today()
    end = ends_on or (start + timedelta(days=int(plan.duration_days) - 1))
    membership = Membership(
        member_user_id=member.id,
        plan_id=plan.id,
        plan_code=plan.code,
        plan_name=plan.name,
        price=plan.price,
        duration_days=plan.duration_days,
        starts_on=start,
        ends_on=end,
        status=status,
        source=source,
    )
    db.add(membership)
    db.commit()
    return membership


def make_payment(
    db: Session,
    member,
    *,
    amount: Any = 700,
    status: str = "CAPTURED",
    provider: str = "SIMULATOR",
    provider_payment_id: str | None = None,
    method: str | None = None,
    purpose: str = "MEMBERSHIP",
    **extra: Any,
):
    from rg_db.models import Payment

    now = utcnow()
    decoded_amount = Decimal(str(amount))
    if purpose == "MEMBERSHIP" and "plan_id" not in extra:
        plan = get_plan(db, "MONTHLY")
        extra["plan_id"] = plan.id
        extra.setdefault("plan_code", plan.code)
        extra.setdefault("plan_name", plan.name)
        extra.setdefault("plan_duration_days", plan.duration_days)
    payment = Payment(
        member_user_id=member.id,
        purpose=purpose,
        provider=provider,
        status=status,
        amount=decoded_amount,
        currency=extra.pop("currency", "INR"),
        provider_payment_id=provider_payment_id,
        method=method,
        signature_verified=(provider == "RAZORPAY" and status in ("CAPTURED", "REFUNDED", "PARTIALLY_REFUNDED")),
        simulated=(provider == "SIMULATOR"),
        captured_at=now if status in ("CAPTURED", "REFUNDED", "PARTIALLY_REFUNDED") else None,
        failed_at=now if status == "FAILED" else None,
        **extra,
    )
    db.add(payment)
    db.commit()
    return payment


def make_attendance(
    db: Session,
    member,
    *,
    day: date | None = None,
    status: str = "VERIFIED",
    method: str | None = None,
    checked_in_at: datetime | None = None,
    notes: str | None = None,
    verified_by=None,
    qr_token_id=None,
):
    from rg_db.models import Attendance

    business_date = day or ist_today()
    if method is None:
        if status == "VERIFIED":
            method = "QR"
        elif status == "SELF_REPORTED":
            method = "SELF_REPORT"
        else:
            method = "MANUAL"
    row = Attendance(
        member_user_id=member.id,
        business_date=business_date,
        status=status,
        method=method,
        checked_in_at=checked_in_at or utcnow(),
        notes=notes,
        verified_by=verified_by,
        qr_token_id=qr_token_id,
    )
    db.add(row)
    db.commit()
    return row


def make_file(
    db: Session,
    *,
    owner,
    purpose: str,
    content_type: str,
    data: bytes,
    is_public: bool = False,
    filename: str | None = None,
):
    from rg_db.models import FileObject

    settings = get_settings()
    bucket = settings.storage_public_bucket if is_public else settings.storage_private_bucket
    ext = (content_type.split("/")[-1].split("+")[0] or "bin").replace("jpeg", "jpg")
    original_name = filename or f"{purpose.lower()}.{ext}"
    key = providers.new_storage_key(purpose.lower(), original_name)
    providers.storage_put(settings, bucket, key, data, content_type)
    row = FileObject(
        owner_user_id=owner.id if owner is not None else None,
        purpose=purpose,
        bucket=bucket,
        object_key=key,
        original_name=original_name,
        content_type=content_type,
        size_bytes=len(data),
        status="READY",
        is_public=is_public,
    )
    db.add(row)
    db.commit()
    return row


def make_product(
    db: Session,
    name: str = "Test Product",
    *,
    variants: list[dict[str, Any]] | None = None,
    slug: str | None = None,
    description: str = "",
    active: bool = True,
):
    from rg_db.models import Product, ProductVariant

    product = Product(
        slug=slug or f"test-{uuid.uuid4().hex[:12]}",
        name=name,
        description=description,
        active=active,
    )
    db.add(product)
    db.flush()
    rows = []
    for index, raw in enumerate(variants or []):
        item = dict(raw)
        size = str(item.get("size") or ("M" if index == 0 else f"S{index}")).upper()
        sku = item.get("sku") or f"SKU-{uuid.uuid4().hex[:10].upper()}"
        variant = ProductVariant(
            product_id=product.id,
            size=size,
            sku=sku,
            price=Decimal(str(item.get("price", "499.00"))),
            stock_on_hand=int(item.get("stock_on_hand", 0)),
            stock_reserved=int(item.get("stock_reserved", 0)),
            active=bool(item.get("active", True)),
        )
        db.add(variant)
        rows.append(variant)
    db.commit()
    return product, rows


# ---------------------------------------------------------------------------
# Razorpay helpers
# ---------------------------------------------------------------------------


def configure_razorpay(monkeypatch, settings) -> None:
    monkeypatch.setattr(providers, "razorpay_configured", lambda _settings=None: True)
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_key_id")
    monkeypatch.setattr(settings, "razorpay_key_secret", "rzp_test_key_secret_1234567890")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "rzp_test_webhook_secret_1234567890")
    monkeypatch.setattr(settings, "razorpay_env", "test")


def webhook_payload(
    event: str,
    *,
    order_id: str,
    payment_id: str,
    amount_paise: int = 70000,
    status: str | None = None,
    currency: str = "INR",
) -> bytes:
    if status is None:
        status = {
            "payment.captured": "captured",
            "payment.failed": "failed",
            "payment.authorized": "authorized",
        }.get(event, event.rsplit(".", 1)[-1])
    body = {
        "event": event,
        "payload": {
            "payment": {
                "entity": {
                    "id": payment_id,
                    "order_id": order_id,
                    "amount": amount_paise,
                    "currency": currency,
                    "status": status,
                    "method": "upi",
                }
            }
        },
    }
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def post_webhook(client: TestClient, raw: bytes, secret: str, event_id: str, *, signature: str | None = None):
    if signature is None:
        signature = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return client.post(
        f"{API}/webhooks/razorpay",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": signature,
            "X-Razorpay-Event-Id": event_id,
        },
    )
