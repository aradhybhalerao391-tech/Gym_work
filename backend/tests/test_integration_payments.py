"""Integration tests for payments: orders, Razorpay verification, webhooks, refunds, offline, receipts (PAY-01..17)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from helpers import (
    API,
    OWNER_ORIGIN,
    assert_error,
    audit_actions,
    configure_razorpay,
    count,
    make_member,
    make_membership,
    make_owner,
    make_payment,
    member_login,
    mget,
    mpost,
    opost,
    outbox_events,
    owner_login,
    owner_reauth,
    post_webhook,
    webhook_payload,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration


def _razorpay_order(client: TestClient, monkeypatch: pytest.MonkeyPatch, settings, *, order_id: str, amount_paise: int = 70000, key: str | None = None) -> dict:
    from app import providers

    configure_razorpay(monkeypatch, settings)
    monkeypatch.setattr(providers, "razorpay_create_order", lambda *a, **k: {"id": order_id, "amount": amount_paise, "currency": "INR"})
    resp = mpost(
        client,
        f"{API}/me/payments/orders",
        json={"plan_code": "MONTHLY"},
        headers={"Idempotency-Key": key or f"order-{order_id}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _sign(settings, order_id: str, payment_id: str) -> str:
    from app import providers

    return providers.razorpay_checkout_signature(settings, order_id, payment_id)


def _verify(client: TestClient, order_id: str, payment_id: str, signature: str):
    return mpost(
        client,
        f"{API}/me/payments/verify",
        json={"razorpay_order_id": order_id, "razorpay_payment_id": payment_id, "razorpay_signature": signature},
    )


def _fake_fetch(monkeypatch: pytest.MonkeyPatch, *, order_for_payment: dict[str, str], status: str = "captured", amount: int = 70000, currency: str = "INR"):
    from app import providers

    def fetch(settings, payment_id: str) -> dict:
        return {
            "id": payment_id,
            "order_id": order_for_payment[payment_id],
            "status": status,
            "amount": amount,
            "currency": currency,
            "method": "upi",
        }

    monkeypatch.setattr(providers, "razorpay_fetch_payment", fetch)


def test_pay01_order_amount_comes_from_db_plan_and_ignores_extra_amount(client: TestClient) -> None:
    member_login(client)
    order = mpost(
        client,
        f"{API}/me/payments/orders",
        json={"plan_code": "MONTHLY", "amount": "1.00", "price": "1.00", "amount_inr": 1},
        headers={"Idempotency-Key": "pay01-key"},
    )
    assert order.status_code == 201, order.text
    body = order.json()
    assert body["amount"] == "700.00"
    assert body["plan"]["price"] == "700.00"
    assert body["provider"] == "SIMULATOR"
    assert body["simulated"] is True
    payment = mget(client, f"{API}/me/payments/{body['payment_id']}")
    assert payment.status_code == 200
    assert payment.json()["amount"] == "700.00"


def test_pay02_order_idempotency_required_replay_and_conflict(client: TestClient) -> None:
    member_login(client)
    missing = mpost(client, f"{API}/me/payments/orders", json={"plan_code": "MONTHLY"})
    assert_error(missing, 400, "IDEMPOTENCY_KEY_REQUIRED")

    first = mpost(client, f"{API}/me/payments/orders", json={"plan_code": "MONTHLY"}, headers={"Idempotency-Key": "pay02-key"})
    assert first.status_code == 201
    assert first.json()["idempotent_replay"] is False
    payment_id = first.json()["payment_id"]

    replay = mpost(client, f"{API}/me/payments/orders", json={"plan_code": "MONTHLY"}, headers={"Idempotency-Key": "pay02-key"})
    assert replay.status_code == 201
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["payment_id"] == payment_id

    conflict = mpost(client, f"{API}/me/payments/orders", json={"plan_code": "QUARTERLY"}, headers={"Idempotency-Key": "pay02-key"})
    assert_error(conflict, 409, "IDEMPOTENCY_CONFLICT")


def test_pay03_invalid_checkout_signature_rejected_without_changes(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, Payment

    member = member_login(client)
    order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay03")
    pid = "pay_test_pay03"
    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay03"})
    bad = _verify(client, "order_test_pay03", pid, "invalid-signature-value")
    assert_error(bad, 400, "PAYMENT_SIGNATURE_INVALID")
    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order["payment_id"]))
    assert payment.status == "CREATED"
    assert payment.provider_payment_id is None
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 0


def test_pay04_valid_signature_provider_failed_marks_failed_no_membership(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, Payment

    member = member_login(client)
    order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay04")
    pid = "pay_test_pay04"
    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay04"}, status="failed")
    result = _verify(client, "order_test_pay04", pid, _sign(settings, "order_test_pay04", pid))
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["verified"] is False
    assert body["status"] == "FAILED"
    assert body["membership"] is None
    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order["payment_id"]))
    assert payment.status == "FAILED"
    assert payment.failed_at is not None
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 0


def test_pay05_amount_mismatch_flags_payment_notifies_owner_no_activation(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, Notification, Payment

    owner, _ = make_owner(db)
    member = member_login(client)
    order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay05")
    pid = "pay_test_pay05"
    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay05"}, amount=69000)
    result = _verify(client, "order_test_pay05", pid, _sign(settings, "order_test_pay05", pid))
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["verified"] is False
    assert body["status"] == "MISMATCH"
    assert body["membership"] is None

    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order["payment_id"]))
    assert payment.status == "PENDING"
    assert payment.provider_payment_id is None
    assert "mismatch" in (payment.notes or "").lower()
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 0
    notes = db.scalars(select(Notification).where(Notification.user_id == owner.id, Notification.type == "PAYMENT_MISMATCH")).all()
    assert len(notes) == 1
    audits = audit_actions(db, "payment.mismatch")
    assert len(audits) == 1
    assert audits[0].after["provider_amount"] == 69000
    assert audits[0].after["expected_amount"] == 70000


def test_pay06_captured_payment_activates_membership_event_audit_outbox_atomically(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, MembershipEvent, Payment

    monkeypatch.delenv("INLINE_OUTBOX", raising=False)
    member = member_login(client)
    order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay06")
    pid = "pay_test_pay06"
    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay06"})
    result = _verify(client, "order_test_pay06", pid, _sign(settings, "order_test_pay06", pid))
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["verified"] is True
    assert body["status"] == "CAPTURED"
    membership = body["membership"]
    assert membership is not None
    assert membership["status"] == "ACTIVE"
    assert membership["source"] == "ONLINE_PAYMENT"

    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order["payment_id"]))
    assert payment.status == "CAPTURED"
    assert payment.signature_verified is True
    assert payment.provider_payment_id == pid
    assert str(payment.membership_id) == membership["id"]
    m = db.get(Membership, uuid.UUID(membership["id"]))
    assert m.member_user_id == uuid.UUID(member["id"])
    events = db.scalars(select(MembershipEvent).where(MembershipEvent.membership_id == m.id)).all()
    assert [e.type for e in events] == ["ACTIVATED"]
    audits = audit_actions(db, "payment.captured")
    assert len(audits) == 1
    assert audits[0].after["membership_id"] == membership["id"]
    outbox = outbox_events(db)
    types = [e.event_type for e in outbox]
    assert "payment.captured" in types
    assert "membership.activated" in types
    assert all(e.status == "PENDING" for e in outbox)


def test_pay07_duplicate_verify_is_idempotent_and_does_not_extend_twice(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, MembershipEvent

    member = member_login(client)
    _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay07")
    pid = "pay_test_pay07"
    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay07"})
    sig = _sign(settings, "order_test_pay07", pid)
    first = _verify(client, "order_test_pay07", pid, sig)
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["idempotent"] is False
    membership_id = first_body["membership"]["id"]

    def boom(*a, **k):
        raise AssertionError("Provider should not be called for an already captured payment")

    from app import providers

    monkeypatch.setattr(providers, "razorpay_fetch_payment", boom)
    second = _verify(client, "order_test_pay07", pid, sig)
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["verified"] is True
    assert second_body["idempotent"] is True
    assert second_body["membership"]["id"] == membership_id
    assert second_body["membership"]["ends_on"] == first_body["membership"]["ends_on"]
    db.expire_all()
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 1
    assert count(db, MembershipEvent, MembershipEvent.membership_id == uuid.UUID(membership_id)) == 1
    assert len(audit_actions(db, "payment.captured")) == 1


def test_pay08_reusing_provider_payment_id_rejected_by_service_and_unique_constraint(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, Payment

    member = member_login(client)
    _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay08a")
    second_order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay08b")
    pid = "pay_test_shared"
    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay08a"}, status="captured")
    first = _verify(client, "order_test_pay08a", pid, _sign(settings, "order_test_pay08a", pid))
    assert first.status_code == 200 and first.json()["verified"] is True

    _fake_fetch(monkeypatch, order_for_payment={pid: "order_test_pay08b"}, status="captured")
    second = _verify(client, "order_test_pay08b", pid, _sign(settings, "order_test_pay08b", pid))
    assert_error(second, 409, "DUPLICATE_PROVIDER_PAYMENT")
    db.expire_all()
    assert db.get(Payment, uuid.UUID(second_order["payment_id"])).status == "CREATED"
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 1

    # The database unique constraint also rejects duplicate provider payment IDs directly.
    other_member = make_member(db)
    with pytest.raises(IntegrityError):
        make_payment(db, other_member, provider="RAZORPAY", status="CAPTURED", provider_payment_id=pid)
    db.rollback()


def test_pay09_invalid_webhook_signature_rejected_and_not_stored(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import PaymentWebhookEvent

    configure_razorpay(monkeypatch, settings)
    raw = webhook_payload("payment.captured", order_id="order_x", payment_id="pay_x", amount_paise=70000)
    bad = post_webhook(client, raw, settings.razorpay_webhook_secret, "evt_bad", signature="0" * 64)
    assert_error(bad, 401, "WEBHOOK_SIGNATURE_INVALID")
    assert count(db, PaymentWebhookEvent) == 0


def test_pay10_webhook_before_verify_captures_and_later_verify_is_same_state(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from app import providers
    from rg_db.models import Membership, Payment, PaymentWebhookEvent

    member = member_login(client)
    order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay10")
    raw = webhook_payload("payment.captured", order_id="order_test_pay10", payment_id="pay_test_pay10", amount_paise=70000)
    hook = post_webhook(client, raw, settings.razorpay_webhook_secret, "evt_pay10")
    assert hook.status_code == 200, hook.text
    assert hook.json()["status"] == "processed"

    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order["payment_id"]))
    assert payment.status == "CAPTURED"
    assert payment.provider_payment_id == "pay_test_pay10"
    membership_id = str(payment.membership_id)
    assert membership_id != "None"
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 1
    assert count(db, PaymentWebhookEvent, PaymentWebhookEvent.event_id == "evt_pay10") == 1

    def boom(*a, **k):
        raise AssertionError("Provider fetch should not run after webhook capture")

    monkeypatch.setattr(providers, "razorpay_fetch_payment", boom)
    verified = _verify(client, "order_test_pay10", "pay_test_pay10", _sign(settings, "order_test_pay10", "pay_test_pay10"))
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["verified"] is True
    assert body["idempotent"] is True
    assert body["membership"]["id"] == membership_id
    db.expire_all()
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 1
    assert len(audit_actions(db, "payment.captured")) == 1


def test_pay11_duplicate_webhook_event_id_is_idempotent(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, PaymentWebhookEvent

    member = member_login(client)
    _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay11")
    raw = webhook_payload("payment.captured", order_id="order_test_pay11", payment_id="pay_test_pay11", amount_paise=70000)
    first = post_webhook(client, raw, settings.razorpay_webhook_secret, "evt_pay11")
    assert first.status_code == 200
    assert first.json()["status"] == "processed"
    second = post_webhook(client, raw, settings.razorpay_webhook_secret, "evt_pay11")
    assert second.status_code == 200
    assert second.json()["status"] == "duplicate"
    db.expire_all()
    assert count(db, PaymentWebhookEvent, PaymentWebhookEvent.event_id == "evt_pay11") == 1
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 1
    assert len(audit_actions(db, "payment.captured")) == 1


def test_pay12_failed_webhook_after_capture_does_not_downgrade(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from rg_db.models import Membership, Payment

    member = member_login(client)
    order = _razorpay_order(client, monkeypatch, settings, order_id="order_test_pay12")
    captured_raw = webhook_payload("payment.captured", order_id="order_test_pay12", payment_id="pay_test_pay12", amount_paise=70000)
    assert post_webhook(client, captured_raw, settings.razorpay_webhook_secret, "evt_pay12_cap").status_code == 200

    failed_raw = webhook_payload("payment.failed", order_id="order_test_pay12", payment_id="pay_test_pay12", amount_paise=70000, status="failed")
    failed = post_webhook(client, failed_raw, settings.razorpay_webhook_secret, "evt_pay12_fail")
    assert failed.status_code == 200, failed.text
    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order["payment_id"]))
    assert payment.status == "CAPTURED"
    assert payment.failed_at is None
    assert count(db, Membership, Membership.member_user_id == uuid.UUID(member["id"])) == 1


def test_pay13_failed_payment_leaves_existing_membership_untouched(client: TestClient, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Membership, Payment

    member = member_login(client)
    current = make_membership(db, db.get(__import__("rg_db.models", fromlist=["User"]).User, uuid.UUID(member["id"])), status="ACTIVE")
    original_end = current.ends_on
    order = mpost(client, f"{API}/me/payments/orders", json={"plan_code": "MONTHLY"}, headers={"Idempotency-Key": "pay13-order"})
    assert order.status_code == 201
    failed = mpost(client, f"{API}/me/payments/{order.json()['payment_id']}/simulate", json={"outcome": "failure"})
    assert failed.status_code == 200
    assert failed.json()["verified"] is False
    assert failed.json()["status"] == "FAILED"
    assert failed.json()["membership"] is None

    db.expire_all()
    payment = db.get(Payment, uuid.UUID(order.json()["payment_id"]))
    assert payment.status == "FAILED"
    assert payment.membership_id is None
    rows = db.scalars(select(Membership).where(Membership.member_user_id == uuid.UUID(member["id"]))).all()
    assert len(rows) == 1
    assert rows[0].ends_on == original_end
    assert rows[0].status == "ACTIVE"
    assert ist_today() <= original_end


def test_pay14_refund_requires_reauth_bounds_amount_and_is_audited(client: TestClient, db) -> None:
    from rg_db.models import Payment

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    member = make_member(db)
    payment = make_payment(db, member, amount=700)

    path = f"{API}/owner/payments/{payment.id}/refund"
    no_reauth = opost(client, path, json={"amount_inr": "100.00", "reason": "Partial refund"}, headers={"Idempotency-Key": "refund-noauth"})
    assert_error(no_reauth, 403, "REAUTH_REQUIRED")

    assert owner_reauth(client, owner, secret).status_code == 200
    too_much = opost(client, path, json={"amount_inr": "700.01", "reason": "Too much"}, headers={"Idempotency-Key": "refund-too-much"})
    assert_error(too_much, 422, "INVALID_REFUND_AMOUNT")

    first = opost(client, path, json={"amount_inr": "300.00", "reason": "Partial refund"}, headers={"Idempotency-Key": "refund-1"})
    assert first.status_code == 201, first.text
    assert first.json()["amount"] == "300.00"
    assert first.json()["status"] == "PROCESSED"
    db.expire_all()
    p = db.get(Payment, payment.id)
    assert p.status == "PARTIALLY_REFUNDED"
    owner_detail = client.get(f"{API}/owner/payments/{payment.id}", headers={"Origin": OWNER_ORIGIN})
    assert owner_detail.status_code == 200
    assert owner_detail.json()["refunded_amount"] == "300.00"
    assert owner_detail.json()["refundable_amount"] == "400.00"

    over_remaining = opost(client, path, json={"amount_inr": "400.01", "reason": "Too much now"}, headers={"Idempotency-Key": "refund-over-remaining"})
    assert_error(over_remaining, 422, "INVALID_REFUND_AMOUNT")

    second = opost(client, path, json={"amount_inr": "400.00", "reason": "Remaining refund"}, headers={"Idempotency-Key": "refund-2"})
    assert second.status_code == 201, second.text
    db.expire_all()
    assert db.get(Payment, payment.id).status == "REFUNDED"

    again = opost(client, path, json={"amount_inr": "1.00", "reason": "Nothing left"}, headers={"Idempotency-Key": "refund-3"})
    assert_error(again, 409, "NOT_REFUNDABLE")

    audits = audit_actions(db, "payment.refunded")
    assert len(audits) == 2
    first_audit = next(a for a in audits if a.reason == "Partial refund")
    second_audit = next(a for a in audits if a.reason == "Remaining refund")
    assert first_audit.actor_user_id == owner.id
    assert first_audit.before["status"] == "CAPTURED"
    assert first_audit.after["amount"] == "300.00"
    assert second_audit.before["status"] == "PARTIALLY_REFUNDED"

    pending = make_payment(db, member, status="PENDING", provider="RAZORPAY")
    not_refundable = opost(client, f"{API}/owner/payments/{pending.id}/refund", json={"amount_inr": "10.00", "reason": "Not captured"}, headers={"Idempotency-Key": "refund-pending"})
    assert_error(not_refundable, 409, "NOT_REFUNDABLE")


def test_pay15_offline_payment_audited_activates_membership_and_member_cannot_create(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Membership, Payment

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    member = make_member(db)

    member_client = client_factory()
    from helpers import member_login, new_phone

    member_login(member_client, phone=new_phone())
    forbidden = mpost(member_client, f"{API}/owner/members/{member.id}/payments/offline", json={"plan_code": "MONTHLY"}, headers={"Idempotency-Key": "member-offline"})
    assert_error(forbidden, 403, "FORBIDDEN")

    path = f"{API}/owner/members/{member.id}/payments/offline"
    missing_key = opost(client, path, json={"plan_code": "MONTHLY", "method": "CASH"})
    assert_error(missing_key, 400, "IDEMPOTENCY_KEY_REQUIRED")

    created = opost(
        client,
        path,
        json={"plan_code": "MONTHLY", "method": "CASH", "reference": "CASH-001", "notes": "Paid at desk"},
        headers={"Idempotency-Key": "offline-pay15"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["payment"]["provider"] == "OFFLINE"
    assert body["payment"]["status"] == "CAPTURED"
    assert body["payment"]["method"] == "CASH"
    assert body["payment"]["amount"] == "700.00"
    assert body["membership"]["status"] == "ACTIVE"
    assert body["membership"]["source"] == "OFFLINE_PAYMENT"
    assert body["membership"]["starts_on"] == ist_today().isoformat()

    db.expire_all()
    payment = db.get(Payment, uuid.UUID(body["payment"]["id"]))
    assert payment.provider == "OFFLINE"
    assert payment.created_by_user_id == owner.id
    assert payment.signature_verified is False
    audits = audit_actions(db, "payment.offline_recorded")
    assert len(audits) == 1
    assert audits[0].actor_user_id == owner.id
    assert audits[0].after["method"] == "CASH"
    assert count(db, Membership, Membership.member_user_id == member.id) == 1
    assert len(audit_actions(db, "payment.captured")) == 1

    future = opost(
        client,
        path,
        json={"plan_code": "MONTHLY", "method": "CASH", "paid_on": (ist_today() + timedelta(days=1)).isoformat()},
        headers={"Idempotency-Key": "offline-future"},
    )
    assert_error(future, 422, "INVALID_DATE")

    other = make_member(db)
    override = opost(
        client,
        f"{API}/owner/members/{other.id}/payments/offline",
        json={"plan_code": "MONTHLY", "method": "OTHER", "amount_inr": "500.00"},
        headers={"Idempotency-Key": "offline-override-no-note"},
    )
    assert_error(override, 422, "NOTE_REQUIRED")


def test_pay16_provider_timeout_on_order_creation_leaves_no_orphan_payment(client: TestClient, db, monkeypatch: pytest.MonkeyPatch, settings) -> None:
    from app import providers
    from rg_db.models import Payment

    configure_razorpay(monkeypatch, settings)

    def timeout(*a, **k):
        raise providers.RazorpayError("timeout")

    monkeypatch.setattr(providers, "razorpay_create_order", timeout)
    member_login(client)
    resp = mpost(client, f"{API}/me/payments/orders", json={"plan_code": "MONTHLY"}, headers={"Idempotency-Key": "pay16-timeout"})
    assert_error(resp, 503, "PAYMENT_PROVIDER_UNAVAILABLE")
    assert "traceback" not in resp.text.lower()
    assert count(db, Payment) == 0


def test_pay17_receipt_only_captured_and_private_to_owner_and_authorized_owner(client: TestClient, client_factory, db, settings) -> None:
    from app import providers
    from rg_db.models import FileObject, Payment

    owner, secret = make_owner(db)
    owner_client = client_factory()
    owner_login(owner_client, owner, secret)

    member_user = member_login(client)
    member_id = uuid.UUID(member_user["id"])
    member = db.get(__import__("rg_db.models", fromlist=["User"]).User, member_id)
    captured = make_payment(db, member, amount=700)
    pending = make_payment(db, member, status="PENDING", provider="RAZORPAY")

    unavailable = mget(client, f"{API}/me/payments/{pending.id}/receipt")
    assert_error(unavailable, 409, "RECEIPT_UNAVAILABLE")

    receipt = mget(client, f"{API}/me/payments/{captured.id}/receipt")
    assert receipt.status_code == 200, receipt.text
    body = receipt.json()
    assert body["content_type"] == "application/pdf"
    assert body["expires_in"] == settings.storage_signed_url_ttl_seconds
    assert body["file_id"]
    url = urlparse(body["url"])
    assert url.path == f"{API}/files/private/{body['file_id']}"

    # Payment owner can fetch via signed URL.
    fetched = client.get(f"{url.path}?{url.query}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.content.startswith(b"%PDF-")
    assert fetched.headers["cache-control"] == "private, no-store"

    # Anonymous and another member cannot use the URL or the member receipt endpoint.
    assert client_factory().get(f"{url.path}?{url.query}").status_code == 401
    stranger = client_factory()
    from helpers import member_login as _login

    _login(stranger)
    assert_error(stranger.get(f"{url.path}?{url.query}"), 401, "UNAUTHENTICATED")
    assert_error(stranger.get(f"{API}/me/payments/{captured.id}/receipt"), 404, "NOT_FOUND")

    # Authorized owner can obtain a receipt URL signed for the owner session.
    owner_receipt = owner_client.get(f"{API}/owner/payments/{captured.id}/receipt", headers={"Origin": OWNER_ORIGIN})
    assert owner_receipt.status_code == 200, owner_receipt.text
    owner_url = urlparse(owner_receipt.json()["url"])
    owner_fetch = owner_client.get(f"{owner_url.path}?{owner_url.query}")
    assert owner_fetch.status_code == 200
    assert owner_fetch.content.startswith(b"%PDF-")

    # The member's signed URL is not valid for the owner session and vice versa.
    assert owner_client.get(f"{url.path}?{url.query}").status_code == 401
    assert client.get(f"{owner_url.path}?{owner_url.query}").status_code == 401

    # Expired signature is rejected even for the payment owner.
    expired = providers.sign_private_file(settings, body["file_id"], str(member.id), ttl_seconds=-5)
    expired_url = urlparse(expired)
    assert_error(client.get(f"{expired_url.path}?{expired_url.query}"), 403, "FILE_LINK_INVALID")

    # Only captured membership payments can get a receipt.
    db.expire_all()
    file_row = db.get(FileObject, uuid.UUID(body["file_id"]))
    assert file_row.purpose == "RECEIPT"
    assert file_row.is_public is False
    assert db.get(Payment, captured.id).status == "CAPTURED"
