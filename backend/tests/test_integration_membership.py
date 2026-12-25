"""Integration tests for membership lifecycle, constraints, payments activation and plan snapshots (MEM-01..12)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import (
    API,
    FIXED_OTP,
    assert_error,
    audit_actions,
    count,
    get_plan,
    make_member,
    make_membership,
    make_owner,
    make_payment,
    member_login,
    member_otp_request,
    mpost,
    new_phone,
    opost,
    owner_login,
    owner_reauth,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration


def _login_existing(client: TestClient, phone: str, name: str | None = None) -> dict:
    requested = member_otp_request(client, phone, name)
    assert requested.status_code == 202, requested.text
    verified = mpost(client, f"{API}/auth/member/otp/verify", json={"phone": phone, "code": FIXED_OTP})
    assert verified.status_code == 200, verified.text
    return verified.json()["user"]


def _create_order_and_pay(client: TestClient, plan_code: str = "MONTHLY") -> dict:
    order = mpost(
        client,
        f"{API}/me/payments/orders",
        json={"plan_code": plan_code},
        headers={"Idempotency-Key": f"order-{plan_code}-{datetime.now().timestamp()}"},
    )
    assert order.status_code == 201, order.text
    paid = mpost(client, f"{API}/me/payments/{order.json()['payment_id']}/simulate", json={"outcome": "success"})
    assert paid.status_code == 200, paid.text
    return paid.json()


def test_mem01_seed_plans_are_monthly_700_30_and_quarterly_2000_90(client: TestClient, db) -> None:
    public = client.get(f"{API}/public/plans")
    assert public.status_code == 200
    plans = {p["code"]: p for p in public.json()}
    assert plans["MONTHLY"]["price"] == "700.00"
    assert plans["MONTHLY"]["duration_days"] == 30
    assert plans["QUARTERLY"]["price"] == "2000.00"
    assert plans["QUARTERLY"]["duration_days"] == 90

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    listed = client.get(f"{API}/owner/plans", headers={"Origin": "http://localhost:3001"})
    assert listed.status_code == 200
    by_code = {p["code"]: p for p in listed.json()["data"]}
    assert by_code["MONTHLY"]["price"] == "700.00"
    assert by_code["QUARTERLY"]["duration_days"] == 90


def test_mem02_second_active_membership_rejected_by_constraint(client: TestClient, db) -> None:
    from app.timeutil import ist_today

    member = make_member(db)
    today = ist_today()
    first = make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="ACTIVE")

    # Non-overlapping dates would pass the exclusion constraint, but the partial unique index blocks a second ACTIVE row.
    with pytest.raises(IntegrityError):
        make_membership(db, member, starts_on=today + timedelta(days=60), ends_on=today + timedelta(days=89), status="ACTIVE")
    db.rollback()

    # The service schedules renewals instead of creating a second ACTIVE membership.
    from app.services import memberships as ms

    payment = make_payment(db, member, status="CREATED", provider="SIMULATOR")
    scheduled = ms.activate_payment(db, payment)
    db.commit()
    assert scheduled is not None
    assert scheduled.status == "SCHEDULED"
    assert scheduled.starts_on == first.ends_on + timedelta(days=1)
    assert count(db, __import__("rg_db.models", fromlist=["Membership"]).Membership, __import__("rg_db.models", fromlist=["Membership"]).Membership.member_user_id == member.id) == 2


def test_mem03_overlapping_non_cancelled_memberships_rejected(client: TestClient, db) -> None:
    from app.timeutil import ist_today

    member = make_member(db)
    today = ist_today()
    make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="ACTIVE")

    with pytest.raises(IntegrityError):
        make_membership(db, member, starts_on=today + timedelta(days=10), ends_on=today + timedelta(days=40), status="SCHEDULED")
    db.rollback()

    with pytest.raises(IntegrityError):
        make_membership(db, member, starts_on=today + timedelta(days=5), ends_on=today + timedelta(days=20), status="SUSPENDED")
    db.rollback()

    # Cancelled periods do not participate in the exclusion constraint.
    cancelled = make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="CANCELLED")
    assert cancelled.status == "CANCELLED"


def test_mem04_captured_payment_with_active_membership_creates_scheduled_next_period(client: TestClient, db) -> None:
    from app.timeutil import ist_today, membership_end

    member_login(client)
    first = _create_order_and_pay(client)
    assert first["verified"] is True
    assert first["membership"]["status"] == "ACTIVE"
    today = ist_today()
    assert first["membership"]["starts_on"] == today.isoformat()
    assert first["membership"]["ends_on"] == membership_end(today, 30).isoformat()

    second = _create_order_and_pay(client)
    assert second["verified"] is True
    assert second["membership"]["status"] == "SCHEDULED"
    expected_start = membership_end(today, 30) + timedelta(days=1)
    assert second["membership"]["starts_on"] == expected_start.isoformat()
    assert second["membership"]["ends_on"] == membership_end(expected_start, 30).isoformat()

    summary = client.get(f"{API}/me/membership", headers={"Origin": "http://localhost:3000"})
    assert summary.status_code == 200
    body = summary.json()
    assert body["effective_status"] == "ACTIVE"
    assert body["current"]["id"] == first["membership"]["id"]
    assert body["scheduled"]["id"] == second["membership"]["id"]
    assert len(body["history"]) == 2
    assert body["renewal"]["starts_on"] == (membership_end(expected_start, 30) + timedelta(days=1)).isoformat()


def test_mem05_scheduled_promoted_on_start_date_by_job_idempotently(client: TestClient, db) -> None:
    from app import jobs
    from app.timeutil import ist_today, utcnow
    from rg_db.models import Membership, MembershipEvent, Notification

    member = make_member(db)
    today = ist_today()
    m = make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="SCHEDULED")

    first = jobs.refresh_all_memberships(db, now=utcnow())
    db.commit()
    assert first["promoted"] == 1
    db.refresh(m)
    assert m.status == "ACTIVE"
    events = db.scalars(select(MembershipEvent).where(MembershipEvent.membership_id == m.id)).all()
    assert [e.type for e in events] == ["ACTIVATED"]
    notes = db.scalars(select(Notification).where(Notification.user_id == member.id, Notification.type == "MEMBERSHIP_STARTED")).all()
    assert len(notes) == 1

    second = jobs.refresh_all_memberships(db, now=utcnow())
    db.commit()
    assert second["promoted"] == 0
    assert count(db, MembershipEvent, MembershipEvent.membership_id == m.id) == 1
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "MEMBERSHIP_STARTED") == 1
    assert db.get(Membership, m.id).status == "ACTIVE"


def test_mem06_expired_membership_denies_checkin_before_job_flips_status(client: TestClient, client_factory, db) -> None:
    from app.services.memberships import effective_status
    from app.timeutil import ist_today

    owner, secret = make_owner(db)
    owner_client = client_factory()
    owner_login(owner_client, owner, secret)

    today = ist_today()
    member = make_member(db, phone="+91" + new_phone())
    m = make_membership(db, member, starts_on=today - timedelta(days=31), ends_on=today - timedelta(days=1), status="ACTIVE")
    assert effective_status(m, today) == "EXPIRED"

    qr = opost(owner_client, f"{API}/owner/qr-tokens")
    assert qr.status_code == 201, qr.text
    qr_body = qr.json()

    member_client = client_factory()
    _login_existing(member_client, member.phone)
    denied = mpost(member_client, f"{API}/me/attendance/qr-checkin", json={"code": qr_body["qr_payload"]})
    assert_error(denied, 403, "MEMBERSHIP_INACTIVE")
    assert denied.json()["error"]["details"]["membership_status"] in ("EXPIRED", "NONE")

    db.expire_all()
    assert db.get(type(m), m.id).status == "ACTIVE"  # stored status not flipped by the job yet
    assert count(db, __import__("rg_db.models", fromlist=["Attendance"]).Attendance) == 0


def test_mem07_extend_updates_end_writes_event_audit_and_rejects_overlap(client: TestClient, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Membership

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    member = make_member(db)
    today = ist_today()
    active = make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="ACTIVE")
    original_end = active.ends_on

    r = opost(client, f"{API}/owner/members/{member.id}/membership/extend", json={"days": 5, "reason": "Goodwill extension", "membership_id": str(active.id)}, headers={"Idempotency-Key": "extend-mem07-1"})
    assert r.status_code == 200, r.text
    assert r.json()["ends_on"] == (original_end + timedelta(days=5)).isoformat()

    detail = client.get(f"{API}/owner/members/{member.id}/memberships", headers={"Origin": "http://localhost:3001"})
    assert detail.status_code == 200
    row = next(x for x in detail.json()["data"] if x["id"] == str(active.id))
    assert any(e["type"] == "EXTENDED" and "Goodwill extension" in (e.get("note") or "") for e in row["events"])
    audits = audit_actions(db, "membership.extended")
    assert len(audits) == 1
    assert audits[0].reason == "Goodwill extension"
    assert audits[0].actor_user_id == owner.id
    assert audits[0].before["ends_on"] == original_end.isoformat()
    assert audits[0].after["days"] == 5

    db.expire_all()
    active = db.get(Membership, active.id)
    scheduled = make_membership(db, member, starts_on=active.ends_on + timedelta(days=1), ends_on=active.ends_on + timedelta(days=30), status="SCHEDULED")
    overlap = opost(client, f"{API}/owner/members/{member.id}/membership/extend", json={"days": 1, "reason": "Overlap check", "membership_id": str(active.id)}, headers={"Idempotency-Key": "extend-mem07-2"})
    assert_error(overlap, 409, "EXTENSION_OVERLAP")
    assert overlap.json()["error"]["details"]["overlaps_until"] == scheduled.starts_on.isoformat()
    db.expire_all()
    assert db.get(Membership, active.id).ends_on == original_end + timedelta(days=5)


def test_mem08_suspend_blocks_access_resume_restores_both_audited(client: TestClient, client_factory, db) -> None:
    owner, secret = make_owner(db)
    owner_client = client_factory()
    owner_login(owner_client, owner, secret)

    member = make_member(db, phone="+91" + new_phone())
    m = make_membership(db, member)
    member_client = client_factory()
    _login_existing(member_client, member.phone)

    qr = opost(owner_client, f"{API}/owner/qr-tokens").json()
    suspended = opost(owner_client, f"{API}/owner/members/{member.id}/membership/suspend", json={"reason": "Payment dispute", "membership_id": str(m.id)})
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["status"] == "SUSPENDED"
    assert audit_actions(db, "membership.suspended")[0].reason == "Payment dispute"

    blocked = mpost(member_client, f"{API}/me/attendance/qr-checkin", json={"code": qr["qr_payload"]})
    assert_error(blocked, 403, "MEMBERSHIP_INACTIVE")
    assert blocked.json()["error"]["details"]["membership_status"] == "SUSPENDED"

    resumed = opost(owner_client, f"{API}/owner/members/{member.id}/membership/resume", json={"reason": "Dispute resolved", "membership_id": str(m.id)})
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "ACTIVE"
    assert audit_actions(db, "membership.resumed")[0].reason == "Dispute resolved"

    checked = mpost(member_client, f"{API}/me/attendance/qr-checkin", json={"code": qr["qr_payload"]})
    assert checked.status_code == 200, checked.text
    assert checked.json()["attendance"]["status"] == "VERIFIED"
    assert checked.json()["attendance"]["method"] == "QR"


def test_mem09_cancel_requires_reauth_audited_and_frees_overlap(client: TestClient, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Membership

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    member = make_member(db)
    today = ist_today()
    m = make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="ACTIVE")

    path = f"{API}/owner/members/{member.id}/membership/cancel"
    assert_error(opost(client, path, json={"reason": "Requested by member"}), 403, "REAUTH_REQUIRED")

    assert owner_reauth(client, owner, secret).status_code == 200
    cancelled = opost(client, path, json={"reason": "Requested by member", "membership_id": str(m.id)})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"
    audit = audit_actions(db, "membership.cancelled")[0]
    assert audit.reason == "Requested by member"
    assert audit.actor_user_id == owner.id
    assert audit.before["status"] == "ACTIVE"
    assert audit.after["status"] == "CANCELLED"

    replacement = make_membership(db, member, starts_on=today, ends_on=today + timedelta(days=29), status="ACTIVE")
    assert replacement.id != m.id
    db.expire_all()
    assert db.get(Membership, m.id).status == "CANCELLED"


def test_mem10_payment_while_suspended_creates_no_membership_and_notifies_owner(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Membership, Notification, Payment

    owner, secret = make_owner(db)
    owner_client = client_factory()
    owner_login(owner_client, owner, secret)

    member = make_member(db, phone="+91" + new_phone())
    m = make_membership(db, member)
    suspended = opost(owner_client, f"{API}/owner/members/{member.id}/membership/suspend", json={"reason": "Suspended for test", "membership_id": str(m.id)})
    assert suspended.status_code == 200, suspended.text

    member_client = client_factory()
    _login_existing(member_client, member.phone)
    result = _create_order_and_pay(member_client)
    assert result["verified"] is True
    assert result["status"] == "CAPTURED"
    assert result["membership_blocked"] is True
    assert result["membership"] is None

    payment_id = result["payment"]["id"]
    db.expire_all()
    payment = db.get(Payment, __import__("uuid").UUID(payment_id))
    assert payment.status == "CAPTURED"
    assert payment.membership_id is None
    assert count(db, Membership, Membership.member_user_id == member.id) == 1
    notes = db.scalars(select(Notification).where(Notification.user_id == owner.id, Notification.type == "PAYMENT_NEEDS_ACTIVATION")).all()
    assert len(notes) == 1
    assert any(a.action == "payment.captured" for a in audit_actions(db))


def test_mem11_activate_from_payment_after_suspension_links_once(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Membership, Notification, Payment

    owner, secret = make_owner(db)
    owner_client = client_factory()
    owner_login(owner_client, owner, secret)

    member = make_member(db, phone="+91" + new_phone())
    m = make_membership(db, member)
    assert opost(owner_client, f"{API}/owner/members/{member.id}/membership/suspend", json={"reason": "Suspended for test", "membership_id": str(m.id)}).status_code == 200

    member_client = client_factory()
    _login_existing(member_client, member.phone)
    result = _create_order_and_pay(member_client)
    payment_id = result["payment"]["id"]

    # Still suspended: activation is refused.
    still = opost(owner_client, f"{API}/owner/members/{member.id}/membership/activate-from-payment", json={"payment_id": payment_id, "reason": "Try while suspended"})
    assert_error(still, 409, "MEMBERSHIP_SUSPENDED")

    resumed = opost(owner_client, f"{API}/owner/members/{member.id}/membership/resume", json={"reason": "Suspension resolved", "membership_id": str(m.id)})
    assert resumed.status_code == 200

    activated = opost(owner_client, f"{API}/owner/members/{member.id}/membership/activate-from-payment", json={"payment_id": payment_id, "reason": "Suspension resolved"})
    assert activated.status_code == 200, activated.text
    body = activated.json()
    assert body["status"] == "SCHEDULED"
    assert body["starts_on"] == (m.ends_on + timedelta(days=1)).isoformat()
    membership_id = body["id"]

    db.expire_all()
    payment = db.get(Payment, __import__("uuid").UUID(payment_id))
    assert str(payment.membership_id) == membership_id
    assert count(db, Membership, Membership.member_user_id == member.id) == 2
    assert any(a.action == "payment.activated_membership" for a in audit_actions(db))
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "MEMBERSHIP_ACTIVATED") == 1

    again = opost(owner_client, f"{API}/owner/members/{member.id}/membership/activate-from-payment", json={"payment_id": payment_id, "reason": "Second attempt"})
    assert_error(again, 409, "NOT_ACTIVATABLE")
    db.expire_all()
    assert count(db, Membership, Membership.member_user_id == member.id) == 2


def test_mem12_plan_price_change_leaves_existing_snapshots_and_is_audited(client: TestClient, db) -> None:
    from rg_db.models import Membership, Payment, Plan

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)

    plan = get_plan(db, "MONTHLY")
    member = make_member(db)
    m = make_membership(db, member)
    payment = make_payment(db, member, amount=700)

    from helpers import opatch

    updated = opatch(client, f"{API}/owner/plans/{plan.id}", json={"price_inr": "800.00"}, headers={"Idempotency-Key": "plan-price-mem12"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["price"] == "800.00"

    audits = audit_actions(db, "plan.updated")
    assert len(audits) == 1
    assert audits[0].before["price"] == "700.00"
    assert audits[0].after["price"] == "800.00"

    db.expire_all()
    assert db.get(Plan, plan.id).price == 800
    assert db.get(Membership, m.id).price == 700
    assert db.get(Payment, payment.id).amount == 700

    member_client = TestClient(client.app)
    member_login(member_client)
    order = mpost(member_client, f"{API}/me/payments/orders", json={"plan_code": "MONTHLY"}, headers={"Idempotency-Key": "price-change-order"})
    assert order.status_code == 201, order.text
    assert order.json()["amount"] == "800.00"
    assert order.json()["plan"]["price"] == "800.00"
    member_client.close()
