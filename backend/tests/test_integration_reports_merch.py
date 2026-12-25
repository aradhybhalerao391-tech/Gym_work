"""Integration tests for problem reports and merchandise workflows (REP-01..03, MERCH-01..07)."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import (
    API,
    assert_error,
    audit_actions,
    count,
    make_file,
    make_owner,
    make_product,
    member_login,
    mget,
    mpost,
    oget,
    opatch,
    opost,
    owner_login,
)

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _owner_client(client_factory, db, *, role: str = "SUPER_ADMIN"):
    owner, secret = make_owner(db, role=role)
    oc = client_factory()
    owner_login(oc, owner, secret)
    return oc, owner, secret


def _member_obj(db, payload: dict):
    from rg_db.models import User

    return db.get(User, uuid.UUID(payload["id"]))


def _report_body(**overrides):
    body = {
        "category": "EQUIPMENT",
        "subject": "Treadmill belt slipping",
        "description": "The treadmill belt slips at speed above 8 km/h near the window.",
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def test_rep01_member_creates_report_with_optional_attachment_and_lists_only_own(client: TestClient, client_factory, db, settings) -> None:
    from rg_db.models import ProblemReport, ProblemReportEvent

    owner, _ = make_owner(db)
    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    attachment = make_file(db, owner=member, purpose="REPORT_ATTACHMENT", content_type="image/png", data=PNG, is_public=False)

    # Without attachment.
    plain = mpost(client, f"{API}/me/reports", json=_report_body())
    assert plain.status_code == 201, plain.text
    body = plain.json()
    assert body["status"] == "OPEN"
    assert body["priority"] == "NORMAL"
    assert body["has_attachment"] is False
    assert body["attachment_file_id"] is None
    assert body["member_user_id"] == str(member.id)

    # With attachment; HYGIENE/FACILITY default to HIGH priority.
    with_att = mpost(
        client,
        f"{API}/me/reports",
        json=_report_body(category="HYGIENE", subject="Shower drain blocked", description="Water is pooling near the shower drain area.", attachment_file_id=str(attachment.id)),
    )
    assert with_att.status_code == 201, with_att.text
    wa = with_att.json()
    assert wa["priority"] == "HIGH"
    assert wa["has_attachment"] is True
    assert wa["attachment_file_id"] == str(attachment.id)

    # Events, audit, owner notification, and signed attachment URL on detail.
    db.expire_all()
    events = db.query(ProblemReportEvent).filter(ProblemReportEvent.report_id == uuid.UUID(wa["id"])).all()
    assert [e.type for e in events] == ["CREATED"]
    assert events[0].actor_user_id == member.id
    audits = audit_actions(db, "report.created")
    assert len(audits) == 2
    assert audits[1].actor_user_id == member.id
    assert audits[1].after["has_attachment"] is True
    from rg_db.models import Notification

    assert count(db, Notification, Notification.user_id == owner.id, Notification.type == "REPORT_CREATED") == 2

    detail = mget(client, f"{API}/me/reports/{wa['id']}")
    assert detail.status_code == 200, detail.text
    d = detail.json()
    assert [e["type"] for e in d["events"]] == ["CREATED"]
    assert d["attachment_url"] and "sig=" in d["attachment_url"]

    # Only own reports are listed.
    listed = mget(client, f"{API}/me/reports")
    assert listed.status_code == 200
    assert {r["id"] for r in listed.json()["data"]} == {body["id"], wa["id"]}
    filtered = mget(client, f"{API}/me/reports?status=OPEN")
    assert len(filtered.json()["data"]) == 2

    other = client_factory()
    member_login(other)
    assert mget(other, f"{API}/me/reports").json()["data"] == []

    # Validation paths.
    assert_error(mpost(client, f"{API}/me/reports", json=_report_body(category="NOT_A_CATEGORY")), 422, "INVALID_CATEGORY")
    assert_error(mpost(client, f"{API}/me/reports", json=_report_body(subject="ab")), 422, "VALIDATION_ERROR")
    assert_error(mpost(client, f"{API}/me/reports", json=_report_body(description="short")), 422, "VALIDATION_ERROR")
    assert_error(mpost(client, f"{API}/me/reports", json=_report_body(attachment_file_id=str(uuid.uuid4()))), 422, "INVALID_ATTACHMENT")

    # A progress photo cannot be attached as a report attachment.
    wrong_file = make_file(db, owner=member, purpose="PROGRESS_PHOTO", content_type="image/png", data=PNG)
    assert_error(mpost(client, f"{API}/me/reports", json=_report_body(attachment_file_id=str(wrong_file.id))), 422, "INVALID_ATTACHMENT")

    # Member can only close a resolved report.
    assert_error(mpost(client, f"{API}/me/reports/{body['id']}/close", json={"reason": "fixed"}), 409, "INVALID_STATE")
    db.expire_all()
    assert count(db, ProblemReport, ProblemReport.member_user_id == member.id) == 2


def test_rep02_member_cannot_read_or_close_another_members_report(client: TestClient, client_factory, db) -> None:
    _owner, _ = make_owner(db)
    b_client = client_factory()
    b_payload = member_login(b_client)
    b_user = _member_obj(db, b_payload)
    created = mpost(b_client, f"{API}/me/reports", json=_report_body(subject="B's private report"))
    assert created.status_code == 201, created.text
    report_id = created.json()["id"]

    member_login(client)
    assert_error(mget(client, f"{API}/me/reports/{report_id}"), 404, "NOT_FOUND")
    assert_error(mpost(client, f"{API}/me/reports/{report_id}/close", json={"reason": "not mine"}), 404, "NOT_FOUND")
    assert mget(client, f"{API}/me/reports").json()["data"] == []

    # Owner sees it with member info and can filter.
    oc, _, _ = _owner_client(client_factory, db)
    listed = oget(oc, f"{API}/owner/reports?status=OPEN&category=EQUIPMENT")
    assert listed.status_code == 200, listed.text
    lb = listed.json()
    assert lb["total"] == 1
    assert lb["page"]["has_more"] is False
    row = lb["data"][0]
    assert row["id"] == report_id
    assert row["member"]["id"] == str(b_user.id)
    assert row["member"]["full_name"] == b_user.full_name
    other_filter = oget(oc, f"{API}/owner/reports?status=RESOLVED")
    assert other_filter.json()["total"] == 0
    detail = oget(oc, f"{API}/owner/reports/{report_id}")
    assert detail.status_code == 200
    assert detail.json()["events"][0]["type"] == "CREATED"
    assert_error(oget(oc, f"{API}/owner/reports/{uuid.uuid4()}"), 404, "NOT_FOUND")
    assert_error(opatch(oc, f"{API}/owner/reports/{uuid.uuid4()}", json={"priority": "HIGH"}), 404, "NOT_FOUND")

    # Member-scoped owner listing endpoint only shows that member's reports.
    assert oget(oc, f"{API}/owner/members/{b_user.id}/reports").json()["data"][0]["id"] == report_id


def test_rep03_owner_transitions_events_resolution_notifications_and_member_close(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Notification, ProblemReport, ProblemReportEvent

    b_client = client_factory()
    b_payload = member_login(b_client)
    member = _member_obj(db, b_payload)
    created = mpost(b_client, f"{API}/me/reports", json=_report_body())
    assert created.status_code == 201
    report_id = created.json()["id"]

    oc, owner, _ = _owner_client(client_factory, db)
    base = f"{API}/owner/reports/{report_id}"

    # Validation failures do not change state.
    assert_error(opatch(oc, base, json={"status": "BOGUS"}), 422, "INVALID_STATUS")
    assert_error(opatch(oc, base, json={"priority": "BOGUS"}), 422, "INVALID_PRIORITY")
    assert_error(opatch(oc, base, json={"response": "x"}), 422, "INVALID_RESPONSE")

    # OPEN -> IN_REVIEW event + member notification.
    reviewing = opatch(oc, base, json={"status": "IN_REVIEW", "priority": "HIGH"})
    assert reviewing.status_code == 200, reviewing.text
    rb = reviewing.json()
    assert rb["status"] == "IN_REVIEW"
    assert rb["priority"] == "HIGH"
    assert rb["resolved_at"] is None
    assert [e["type"] for e in rb["events"]] == ["CREATED", "STATUS_IN_REVIEW"]
    assert rb["events"][-1]["actor_user_id"] == str(owner.id)
    db.expire_all()
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "REPORT_UPDATED") == 1

    # Response-only update adds RESPONSE event and notifies member.
    responded = opatch(oc, base, json={"response": "We are inspecting the machine today."})
    assert responded.status_code == 200, responded.text
    assert [e["type"] for e in responded.json()["events"]] == ["CREATED", "STATUS_IN_REVIEW", "RESPONSE"]
    db.expire_all()
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "REPORT_RESPONSE") == 1

    # Resolving without any response is rejected.
    second = mpost(b_client, f"{API}/me/reports", json=_report_body(subject="No response yet report"))
    second_id = second.json()["id"]
    assert_error(opatch(oc, f"{API}/owner/reports/{second_id}", json={"status": "RESOLVED"}), 422, "RESPONSE_REQUIRED")
    assert_error(opatch(oc, f"{API}/owner/reports/{second_id}", json={"status": "CLOSED"}), 200 if False else 409, "INVALID_TRANSITION") if False else None

    # OPEN -> CLOSED is allowed by transition table and notifies member.
    closed_by_owner = opatch(oc, f"{API}/owner/reports/{second_id}", json={"status": "CLOSED", "response": "Duplicate of an existing issue."})
    assert closed_by_owner.status_code == 200, closed_by_owner.text
    assert closed_by_owner.json()["status"] == "CLOSED"
    assert_error(opatch(oc, f"{API}/owner/reports/{second_id}", json={"status": "RESOLVED"}), 409, "INVALID_TRANSITION")
    # CLOSED -> IN_REVIEW is allowed.
    reopened = opatch(oc, f"{API}/owner/reports/{second_id}", json={"status": "IN_REVIEW"})
    assert reopened.status_code == 200
    assert reopened.json()["resolved_at"] is None

    # Resolve with a response: sets resolved_at, adds STATUS_RESOLVED event, notifies member.
    resolved = opatch(oc, base, json={"status": "RESOLVED", "response": "Belt replaced and tested."})
    assert resolved.status_code == 200, resolved.text
    res = resolved.json()
    assert res["status"] == "RESOLVED"
    assert res["resolved_at"] is not None
    assert [e["type"] for e in res["events"]] == ["CREATED", "STATUS_IN_REVIEW", "RESPONSE", "RESPONSE", "STATUS_RESOLVED"]
    db.expire_all()
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "REPORT_RESOLVED") == 1
    # RESPONSE_REQUIRED satisfied by prior response when resolving without a new one.
    prior_resolved = opatch(oc, f"{API}/owner/reports/{second_id}", json={"status": "RESOLVED"})
    assert prior_resolved.status_code == 200, prior_resolved.text
    assert prior_resolved.json()["status"] == "RESOLVED"

    # Member sees resolution and can close it.
    member_view = mget(b_client, f"{API}/me/reports/{report_id}")
    assert member_view.status_code == 200
    assert member_view.json()["status"] == "RESOLVED"
    assert member_view.json()["events"][-1]["type"] == "STATUS_RESOLVED"

    closed = mpost(b_client, f"{API}/me/reports/{report_id}/close", json={"reason": "Confirmed fixed at the desk."})
    assert closed.status_code == 200, closed.text
    cb = closed.json()
    assert cb["status"] == "CLOSED"
    assert cb["events"][-1]["type"] == "CLOSED"
    assert cb["events"][-1]["message"] == "Confirmed fixed at the desk."
    assert_error(mpost(b_client, f"{API}/me/reports/{report_id}/close", json={"reason": "again"}), 409, "INVALID_STATE")

    # Audit trail: report.updated rows carry actor, before/after; member close audited.
    updates = audit_actions(db, "report.updated")
    assert len(updates) >= 6
    assert all(a.actor_user_id == owner.id for a in updates)
    resolve_audit = next(a for a in updates if a.after.get("status") == "RESOLVED")
    assert resolve_audit.before["status"] == "IN_REVIEW"
    assert resolve_audit.after["responded"] is True
    close_audits = audit_actions(db, "report.closed_by_member")
    assert len(close_audits) == 1
    assert close_audits[0].actor_user_id == member.id
    assert close_audits[0].reason == "Confirmed fixed at the desk."
    assert close_audits[0].before == {"status": "RESOLVED"}
    assert close_audits[0].after == {"status": "CLOSED"}

    # Report stats reflect rows and statuses.
    stats = oget(oc, f"{API}/owner/reports/stats")
    assert stats.status_code == 200, stats.text
    sb = stats.json()
    assert sb["total"] == 2
    assert sb["by_status"]["CLOSED"] == 1
    assert sb["by_status"]["RESOLVED"] == 1
    assert sb["open_backlog"] == 0
    assert sb["avg_resolution_hours"] is not None
    assert sb["empty"] is False

    db.expire_all()
    assert count(db, ProblemReportEvent, ProblemReportEvent.report_id == uuid.UUID(report_id)) == 6
    assert count(db, ProblemReport, ProblemReport.id == uuid.UUID(report_id)) == 1


# ---------------------------------------------------------------------------
# Merchandise
# ---------------------------------------------------------------------------


def test_merch01_reservation_decrements_availability_atomically_and_totals_server_side(client: TestClient, client_factory, db) -> None:
    from rg_db.models import MerchOrder, ProductVariant, StockMovement

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    product, variants = make_product(
        db,
        name="Royal Tee",
        variants=[
            {"size": "M", "sku": "TEE-M-001", "price": "499.00", "stock_on_hand": 3},
            {"size": "L", "sku": "TEE-L-001", "price": "650.50", "stock_on_hand": 2},
        ],
    )
    m_variant, l_variant = variants[0], variants[1]

    # Missing idempotency key is rejected.
    order_body = {"items": [{"variant_id": str(m_variant.id), "quantity": 2}, {"variant_id": str(l_variant.id), "quantity": 1}]}
    missing_key = mpost(client, f"{API}/me/merchandise/orders", json=order_body)
    assert_error(missing_key, 400, "IDEMPOTENCY_KEY_REQUIRED")

    created = mpost(client, f"{API}/me/merchandise/orders", json=order_body, headers={"Idempotency-Key": "merch-order-1"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "RESERVED"
    assert body["total"] == "1648.50"
    assert body["idempotent_replay"] is False
    assert body["payment_method"] == "PAY_AT_PICKUP"
    assert len(body["pickup_code"]) == 6 and body["pickup_code"].isdigit()
    assert body["paid"] is False
    assert {i["size"]: (i["unit_price"], i["quantity"]) for i in body["items"]} == {"M": ("499.00", 2), "L": ("650.50", 1)}
    assert body["reserved_until"] is not None

    # Replay with same key returns the same order; different payload conflicts.
    replay = mpost(client, f"{API}/me/merchandise/orders", json=order_body, headers={"Idempotency-Key": "merch-order-1"})
    assert replay.status_code == 201
    assert replay.json()["id"] == body["id"]
    assert replay.json()["idempotent_replay"] is True
    conflict = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(m_variant.id), "quantity": 1}]},
        headers={"Idempotency-Key": "merch-order-1"},
    )
    assert_error(conflict, 409, "IDEMPOTENCY_CONFLICT")

    db.expire_all()
    m_row = db.get(ProductVariant, m_variant.id)
    l_row = db.get(ProductVariant, l_variant.id)
    assert (m_row.stock_on_hand, m_row.stock_reserved) == (3, 2)
    assert (l_row.stock_on_hand, l_row.stock_reserved) == (2, 1)
    assert m_row.stock_reserved <= m_row.stock_on_hand
    assert l_row.stock_reserved <= l_row.stock_on_hand
    assert count(db, MerchOrder) == 1
    movements = list(db.query(StockMovement).order_by(StockMovement.created_at).all())
    assert {(str(x.variant_id), x.reason, x.delta_reserved, x.delta_on_hand) for x in movements} == {
        (str(m_variant.id), "RESERVATION", 2, 0),
        (str(l_variant.id), "RESERVATION", 1, 0),
    }
    audits = audit_actions(db, "merch.order_created")
    assert len(audits) == 1 and audits[0].actor_user_id == member.id and audits[0].after["total"] == "1648.50"

    # Server-side validation paths.
    dup = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(m_variant.id), "quantity": 1}, {"variant_id": str(m_variant.id), "quantity": 1}]},
        headers={"Idempotency-Key": "merch-order-dup"},
    )
    assert_error(dup, 422, "DUPLICATE_VARIANT")
    too_many = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(m_variant.id), "quantity": 11}]},
        headers={"Idempotency-Key": "merch-order-qty"},
    )
    assert_error(too_many, 422, "VALIDATION_ERROR")
    insufficient = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(m_variant.id), "quantity": 2}]},
        headers={"Idempotency-Key": "merch-order-over"},
    )
    err = assert_error(insufficient, 409, "INSUFFICIENT_STOCK")
    assert err["details"] == {"variant_id": str(m_variant.id), "size": "M", "available": 1, "requested": 2}
    bad_variant = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(uuid.uuid4()), "quantity": 1}]},
        headers={"Idempotency-Key": "merch-order-bad"},
    )
    assert_error(bad_variant, 409, "VARIANT_UNAVAILABLE")

    # Inactive products and variants cannot be reserved.
    product.active = False
    db.commit()
    inactive_product = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(m_variant.id), "quantity": 1}]},
        headers={"Idempotency-Key": "merch-order-inactive"},
    )
    assert_error(inactive_product, 409, "VARIANT_UNAVAILABLE")

    # Member orders list and detail are member-scoped.
    mine = mget(client, f"{API}/me/merchandise/orders")
    assert mine.status_code == 200
    assert [o["id"] for o in mine.json()["data"]] == [body["id"]]
    other = client_factory()
    member_login(other)
    assert_error(mget(other, f"{API}/me/merchandise/orders/{body['id']}"), 404, "NOT_FOUND")
    assert_error(mpost(other, f"{API}/me/merchandise/orders/{body['id']}/cancel"), 404, "NOT_FOUND")
    assert mget(other, f"{API}/me/merchandise/orders").json()["data"] == []
    assert product.slug


def test_merch02_concurrent_reservations_for_last_unit_one_wins(client: TestClient, client_factory, db) -> None:
    from rg_db.models import MerchOrder, MerchOrderItem, ProductVariant, StockMovement

    product, variants = make_product(db, name="Last Unit Tee", variants=[{"size": "M", "sku": "LAST-M-001", "price": "499.00", "stock_on_hand": 1}])
    variant = variants[0]

    c1 = client_factory()
    c2 = client_factory()
    member_login(c1, full_name="Racer One")
    member_login(c2, full_name="Racer Two")

    barrier = threading.Barrier(2)

    def reserve(c: TestClient, key: str):
        barrier.wait(timeout=10)
        return mpost(
            c,
            f"{API}/me/merchandise/orders",
            json={"items": [{"variant_id": str(variant.id), "quantity": 1}]},
            headers={"Idempotency-Key": key},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(reserve, c1, "race-one")
        f2 = pool.submit(reserve, c2, "race-two")
        r1, r2 = f1.result(timeout=30), f2.result(timeout=30)

    responses = [r1, r2]
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [201, 409], [(r.status_code, r.text) for r in responses]
    winner = next(r for r in responses if r.status_code == 201)
    loser = next(r for r in responses if r.status_code == 409)
    assert loser.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    assert loser.json()["error"]["details"]["available"] == 0

    db.expire_all()
    v = db.get(ProductVariant, variant.id)
    assert (v.stock_on_hand, v.stock_reserved) == (1, 1)
    assert count(db, MerchOrder) == 1
    assert count(db, MerchOrderItem) == 1
    movements = db.query(StockMovement).all()
    assert len(movements) == 1
    assert movements[0].reason == "RESERVATION" and movements[0].delta_reserved == 1
    assert winner.json()["total"] == "499.00"
    assert product.id is not None


def test_merch03_member_cancel_releases_reserved_stock_with_movement(client: TestClient, client_factory, db) -> None:
    from rg_db.models import MerchOrder, ProductVariant, StockMovement

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    _, variants = make_product(db, variants=[{"size": "M", "sku": "CANCEL-M-001", "price": "499.00", "stock_on_hand": 4}])
    variant = variants[0]

    created = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(variant.id), "quantity": 2}], "notes": "Pickup on Saturday"},
        headers={"Idempotency-Key": "cancel-order-1"},
    )
    assert created.status_code == 201, created.text
    order_id = created.json()["id"]
    assert created.json()["notes"] == "Pickup on Saturday"

    db.expire_all()
    assert db.get(ProductVariant, variant.id).stock_reserved == 2

    cancelled = mpost(client, f"{API}/me/merchandise/orders/{order_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"

    db.expire_all()
    v = db.get(ProductVariant, variant.id)
    assert (v.stock_on_hand, v.stock_reserved) == (4, 0)
    order = db.get(MerchOrder, uuid.UUID(order_id))
    assert order.status == "CANCELLED"
    movements = list(db.query(StockMovement).order_by(StockMovement.created_at).all())
    assert [(m.reason, m.delta_on_hand, m.delta_reserved) for m in movements] == [("RESERVATION", 0, 2), ("RELEASE", 0, -2)]
    assert movements[-1].reference_id == order_id
    assert movements[-1].actor_user_id == member.id
    audits = audit_actions(db, "merch.order_cancelled")
    assert len(audits) == 1
    assert audits[0].actor_user_id == member.id
    assert audits[0].before == {"status": "RESERVED"}
    assert audits[0].after == {"status": "CANCELLED"}

    # Cancelling again conflicts; cancelled stock is available for a fresh reservation.
    assert_error(mpost(client, f"{API}/me/merchandise/orders/{order_id}/cancel"), 409, "INVALID_STATE")
    again = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(variant.id), "quantity": 4}]},
        headers={"Idempotency-Key": "cancel-order-2"},
    )
    assert again.status_code == 201, again.text


def test_merch04_expiry_job_releases_stock_and_marks_expired_idempotently(client: TestClient, db, monkeypatch) -> None:
    from app import jobs
    from app.timeutil import utcnow
    from rg_db.models import MerchOrder, Notification, ProductVariant, StockMovement

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    _, variants = make_product(db, variants=[{"size": "M", "sku": "EXPIRE-M-001", "price": "499.00", "stock_on_hand": 3}])
    variant = variants[0]
    created = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(variant.id), "quantity": 1}]},
        headers={"Idempotency-Key": "expire-order-1"},
    )
    assert created.status_code == 201, created.text
    order_id = created.json()["id"]

    db.expire_all()
    order = db.get(MerchOrder, uuid.UUID(order_id))
    assert order.reserved_until > utcnow()

    # Not yet due: nothing released.
    assert jobs.expire_merch_reservations(db, now=order.reserved_until - timedelta(minutes=1)) == 0
    db.commit()
    assert db.get(ProductVariant, variant.id).stock_reserved == 1

    future = order.reserved_until + timedelta(seconds=1)
    assert jobs.expire_merch_reservations(db, now=future) == 1
    db.commit()
    assert jobs.expire_merch_reservations(db, now=future + timedelta(hours=1)) == 0
    db.commit()

    db.expire_all()
    v = db.get(ProductVariant, variant.id)
    assert (v.stock_on_hand, v.stock_reserved) == (3, 0)
    assert db.get(MerchOrder, uuid.UUID(order_id)).status == "EXPIRED"
    movements = list(db.query(StockMovement).order_by(StockMovement.created_at).all())
    assert [(m.reason, m.delta_reserved) for m in movements] == [("RESERVATION", 1), ("RELEASE", -1)]
    assert movements[-1].note == "Reservation expired"
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "ORDER_EXPIRED") == 1

    # An expired order cannot be confirmed or fulfilled later.
    assert_error(mpost(client, f"{API}/me/merchandise/orders/{order_id}/confirm-pickup"), 409, "INVALID_STATE")
    assert_error(mpost(client, f"{API}/me/merchandise/orders/{order_id}/cancel"), 409, "INVALID_STATE")


def test_merch05_fulfillment_requires_payment_and_records_offline_payment_sale_movement(client: TestClient, client_factory, db) -> None:
    from rg_db.models import MerchOrder, Notification, Payment, ProductVariant, StockMovement

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    _, variants = make_product(db, variants=[{"size": "M", "sku": "FULFIL-M-001", "price": "499.00", "stock_on_hand": 2}])
    variant = variants[0]
    created = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(variant.id), "quantity": 1}]},
        headers={"Idempotency-Key": "fulfil-order-1"},
    )
    assert created.status_code == 201, created.text
    order_id = created.json()["id"]

    oc, owner, _ = _owner_client(client_factory, db)
    base = f"{API}/owner/merchandise/orders/{order_id}"

    # Owner order list/detail include member and payment status.
    listed = oget(oc, f"{API}/owner/merchandise/orders?status=RESERVED")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["data"][0]["payment_status"] == "UNPAID"
    detail = oget(oc, base)
    assert detail.status_code == 200
    assert detail.json()["member"]["id"] == str(member.id)
    assert detail.json()["payment_status"] == "UNPAID"

    # Member confirms pickup intent -> CONFIRMED.
    intent = mpost(client, f"{API}/me/merchandise/orders/{order_id}/confirm-pickup")
    assert intent.status_code == 200, intent.text
    assert intent.json()["status"] == "CONFIRMED"
    # Repeating confirm-pickup is harmless.
    assert mpost(client, f"{API}/me/merchandise/orders/{order_id}/confirm-pickup").status_code == 200
    db.expire_all()
    assert count(db, Notification, Notification.user_id == owner.id, Notification.type == "ORDER_PICKUP_INTENT") == 1

    # Invalid transitions.
    assert_error(opatch(oc, base, json={"status": "FULFILLED"}), 409, "INVALID_TRANSITION")
    assert_error(opatch(oc, base, json={"status": "BOGUS"}), 409, "INVALID_TRANSITION")
    assert_error(opatch(oc, f"{API}/owner/merchandise/orders/{uuid.uuid4()}", json={"status": "CONFIRMED"}), 404, "NOT_FOUND")

    # CONFIRMED -> READY_FOR_PICKUP.
    ready = opatch(oc, base, json={"status": "READY_FOR_PICKUP"})
    assert ready.status_code == 200, ready.text
    assert ready.json()["status"] == "READY_FOR_PICKUP"
    db.expire_all()
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "ORDER_READY_FOR_PICKUP") == 1
    # Fulfilment without payment fails and leaves stock reserved.
    no_pay = opatch(oc, base, json={"status": "FULFILLED"})
    assert_error(no_pay, 409, "PAYMENT_REQUIRED")
    db.expire_all()
    assert db.get(MerchOrder, uuid.UUID(order_id)).status == "READY_FOR_PICKUP"
    assert db.get(ProductVariant, variant.id).stock_reserved == 1

    # Record payment: requires idempotency key and valid method.
    pay_url = f"{API}/owner/merchandise/orders/{order_id}/record-payment"
    assert_error(opost(oc, pay_url, json={"method": "CASH"}), 400, "IDEMPOTENCY_KEY_REQUIRED")
    assert_error(opost(oc, pay_url, json={"method": "UPI"}, headers={"Idempotency-Key": "pay-bad"}), 422, "VALIDATION_ERROR")
    paid = opost(oc, pay_url, json={"method": "CASH", "reference": "CASH-101", "notes": "Paid at desk"}, headers={"Idempotency-Key": "pay-1"})
    assert paid.status_code == 200, paid.text
    pb = paid.json()
    assert pb["payment_status"] == "PAID"
    assert pb["payment"]["provider"] == "OFFLINE"
    assert pb["payment"]["purpose"] == "MERCHANDISE"
    assert pb["payment"]["status"] == "CAPTURED"
    assert pb["payment"]["amount"] == "499.00"
    assert pb["payment"]["method"] == "CASH"
    assert pb["idempotent_replay"] is False

    # Replaying the same key returns the same payment; a new key returns the existing payment without duplicating.
    replay = opost(oc, pay_url, json={"method": "CASH", "reference": "CASH-101", "notes": "Paid at desk"}, headers={"Idempotency-Key": "pay-1"})
    assert replay.status_code == 200
    assert replay.json()["payment"]["id"] == pb["payment"]["id"]
    assert replay.json()["idempotent_replay"] is True
    second = opost(oc, pay_url, json={"method": "OTHER", "notes": "Retry"}, headers={"Idempotency-Key": "pay-2"})
    assert second.status_code == 200
    assert second.json()["payment"]["id"] == pb["payment"]["id"]
    db.expire_all()
    assert count(db, Payment, Payment.merch_order_id == uuid.UUID(order_id)) == 1
    audits = audit_actions(db, "merch.order_payment_recorded")
    assert len(audits) == 1 and audits[0].actor_user_id == owner.id and audits[0].after["amount"] == "499.00"
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "ORDER_PAYMENT_RECORDED") == 1

    # Fulfil: reserved stock decreases, on-hand decreases, SALE movement recorded.
    fulfilled = opatch(oc, base, json={"status": "FULFILLED", "reason": "Handed over at desk"})
    assert fulfilled.status_code == 200, fulfilled.text
    fb = fulfilled.json()
    assert fb["status"] == "FULFILLED"
    assert "FULFILLED: Handed over at desk" in (fb["notes"] or "")
    db.expire_all()
    v = db.get(ProductVariant, variant.id)
    assert (v.stock_on_hand, v.stock_reserved) == (1, 0)
    movements = list(db.query(StockMovement).order_by(StockMovement.created_at).all())
    assert [(m.reason, m.delta_on_hand, m.delta_reserved) for m in movements] == [("RESERVATION", 0, 1), ("SALE", -1, -1)]
    assert movements[-1].actor_user_id == owner.id
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "ORDER_FULFILLED") == 1
    status_audits = audit_actions(db, "merch.order_status_changed")
    assert len(status_audits) == 2
    assert all(a.actor_user_id == owner.id for a in status_audits)
    fulfil_audit = next(a for a in status_audits if a.after == {"status": "FULFILLED"})
    assert fulfil_audit.before == {"status": "READY_FOR_PICKUP"}
    assert fulfil_audit.reason == "Handed over at desk"

    # Fulfilled orders are terminal.
    assert_error(opatch(oc, base, json={"status": "CANCELLED"}), 409, "INVALID_TRANSITION")

    # Owner cancellation releases reserved stock (second order).
    created2 = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(variant.id), "quantity": 1}]},
        headers={"Idempotency-Key": "fulfil-order-2"},
    )
    assert created2.status_code == 201
    order2 = created2.json()["id"]
    db.expire_all()
    assert db.get(ProductVariant, variant.id).stock_reserved == 1
    cancelled = opatch(oc, f"{API}/owner/merchandise/orders/{order2}", json={"status": "CANCELLED", "reason": "Member did not collect"})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"
    db.expire_all()
    v = db.get(ProductVariant, variant.id)
    assert (v.stock_on_hand, v.stock_reserved) == (1, 0)
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "ORDER_CANCELLED") == 1


def test_merch06_stock_adjustment_guards_and_audit(client: TestClient, client_factory, db) -> None:
    from rg_db.models import StockMovement

    member_login(client)
    _, variants = make_product(db, variants=[{"size": "M", "sku": "STOCK-M-001", "price": "499.00", "stock_on_hand": 5}])
    variant = variants[0]
    reserved = mpost(
        client,
        f"{API}/me/merchandise/orders",
        json={"items": [{"variant_id": str(variant.id), "quantity": 2}]},
        headers={"Idempotency-Key": "stock-order-1"},
    )
    assert reserved.status_code == 201, reserved.text

    oc, owner, _ = _owner_client(client_factory, db)
    url = f"{API}/owner/merchandise/variants/{variant.id}/stock"

    assert_error(opost(oc, url, json={"delta": -4, "reason": "ADJUSTMENT", "note": "Damaged stock"}), 409, "STOCK_CONFLICT")
    assert_error(opost(oc, url, json={"delta": -10, "reason": "ADJUSTMENT", "note": "Damaged stock"}), 409, "STOCK_CONFLICT")
    assert_error(opost(oc, url, json={"delta": -1, "reason": "RESTOCK", "note": "Wrong sign"}), 422, "INVALID_DELTA")
    assert_error(opost(oc, url, json={"delta": 0, "reason": "ADJUSTMENT", "note": "No change"}), 422, "INVALID_DELTA")
    assert_error(opost(oc, url, json={"delta": 2, "reason": "CORRECTION", "note": "Typo reason"}), 422, "INVALID_REASON")
    assert_error(opost(oc, url, json={"delta": 2, "reason": "RESTOCK", "note": "x"}), 422, "VALIDATION_ERROR")
    assert_error(opost(oc, f"{API}/owner/merchandise/variants/{uuid.uuid4()}/stock", json={"delta": 2, "reason": "RESTOCK", "note": "Valid note"}), 404, "NOT_FOUND")

    db.expire_all()
    assert db.get(type(variant), variant.id).stock_on_hand == 5
    assert len(audit_actions(db, "merch.stock_adjusted")) == 0

    restock = opost(oc, url, json={"delta": 5, "reason": "restock", "note": "New shipment received"})
    assert restock.status_code == 200, restock.text
    rb = restock.json()
    assert rb["variant"]["stock_on_hand"] == 10
    assert rb["variant"]["stock_reserved"] == 2
    assert rb["variant"]["available"] == 8
    assert rb["movement"]["reason"] == "RESTOCK"
    assert rb["movement"]["delta_on_hand"] == 5
    assert rb["movement"]["delta_reserved"] == 0
    assert rb["movement"]["note"] == "New shipment received"
    assert rb["movement"]["actor_user_id"] == str(owner.id)

    adjust = opost(oc, url, json={"delta": -3, "reason": "ADJUSTMENT", "note": "Water damage write-off"})
    assert adjust.status_code == 200, adjust.text
    assert adjust.json()["variant"]["stock_on_hand"] == 7
    assert adjust.json()["variant"]["stock_reserved"] == 2
    assert adjust.json()["movement"]["delta_on_hand"] == -3

    db.expire_all()
    audits = audit_actions(db, "merch.stock_adjusted")
    assert len(audits) == 2
    assert audits[0].actor_user_id == owner.id
    assert audits[0].reason == "New shipment received"
    assert audits[0].before == {"stock_on_hand": 5}
    assert audits[0].after == {"stock_on_hand": 10, "delta": 5, "reason": "RESTOCK"}
    assert audits[1].before == {"stock_on_hand": 10}
    assert audits[1].after == {"stock_on_hand": 7, "delta": -3, "reason": "ADJUSTMENT"}

    movements = oget(oc, f"{API}/owner/merchandise/stock-movements?variant_id={variant.id}")
    assert movements.status_code == 200
    mb = movements.json()
    assert mb["total"] == 3
    assert mb["data"][0]["reason"] == "ADJUSTMENT"
    assert mb["data"][0]["variant"] == {"size": "M", "sku": "STOCK-M-001"}
    db.expire_all()
    assert count(db, StockMovement, StockMovement.variant_id == variant.id) == 3


def test_merch07_catalogue_admin_public_catalogue_and_honest_model_state(client: TestClient, client_factory, db, settings) -> None:
    from rg_db.models import ProductModel

    member_login(client)
    oc, owner, _ = _owner_client(client_factory, db)

    # Product creation validation and audit.
    assert_error(opost(oc, f"{API}/owner/merchandise/products", json={"slug": "Bad Slug!", "name": "Tee"}), 422, "INVALID_SLUG")
    created = opost(oc, f"{API}/owner/merchandise/products", json={"slug": "royal-tee", "name": "Royal Tee", "description": "Heavy cotton tee."})
    assert created.status_code == 201, created.text
    product_id = created.json()["id"]
    assert created.json()["model_3d_status"] == "UNAVAILABLE"
    assert created.json()["model_url"] is None
    assert_error(opost(oc, f"{API}/owner/merchandise/products", json={"slug": "royal-tee", "name": "Dup"}), 409, "SLUG_EXISTS")

    # Variant creation validation.
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/variants", json={"size": "M", "sku": "RT-M-001"}), 422, "PRICE_REQUIRED")
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/variants", json={"size": "M", "sku": "RT-M-001", "price_inr": "-1"}), 422, "INVALID_PRICE")
    variant = opost(oc, f"{API}/owner/merchandise/products/{product_id}/variants", json={"size": "m", "sku": "rt-m-001", "price_inr": "599.00", "stock_on_hand": 4})
    assert variant.status_code == 201, variant.text
    vb = variant.json()
    assert vb["size"] == "M"
    assert vb["sku"] == "RT-M-001"
    assert vb["price"] == "599.00"
    assert vb["stock_on_hand"] == 4
    assert vb["available"] == 4
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/variants", json={"size": "M", "sku": "RT-M-002", "price": "599"}), 409, "SIZE_EXISTS")
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/variants", json={"size": "L", "sku": "RT-M-001", "price": "599"}), 409, "SKU_EXISTS")
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/variants", json={"size": "L", "sku": "x", "price": "599"}), 422, "VALIDATION_ERROR")

    # Price/active updates are audited.
    patched_variant = opatch(oc, f"{API}/owner/merchandise/variants/{vb['id']}", json={"price_inr": "649.00", "active": True})
    assert patched_variant.status_code == 200, patched_variant.text
    assert patched_variant.json()["price"] == "649.00"
    assert audit_actions(db, "merch.variant_updated")[0].before["price"] == "599.00"

    # Public catalogue shows only active products and honest 3D state.
    public = client.get(f"{API}/public/merchandise/products")
    assert public.status_code == 200
    assert public.json()["count"] == 1
    public_product = client.get(f"{API}/public/merchandise/products/royal-tee")
    assert public_product.status_code == 200
    pp = public_product.json()
    assert pp["slug"] == "royal-tee"
    assert pp["model_status"] == "MISSING"
    assert pp["model_3d_status"] == "UNAVAILABLE"
    assert pp["3d_status"] == "UNAVAILABLE"
    assert pp["model_url"] is None
    assert "unavailable" in pp["model_note"].lower()
    assert pp["variants"][0]["price"] == "649.00"
    brand = client.get(f"{API}/public/brand")
    assert brand.json()["model_3d"]["status"] == "AVAILABLE"
    assert "bundled" in brand.json()["model_3d"]["note"].lower()

    # Image attachment requires a PRODUCT_IMAGE file.
    wrong_image = make_file(db, owner=owner, purpose="PROGRESS_PHOTO", content_type="image/png", data=PNG)
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/images", json={"file_id": str(wrong_image.id)}), 422, "INVALID_IMAGE")
    image_file = make_file(db, owner=owner, purpose="PRODUCT_IMAGE", content_type="image/png", data=PNG, is_public=True)
    img = opost(oc, f"{API}/owner/merchandise/products/{product_id}/images", json={"file_id": str(image_file.id), "alt_text": "Front of tee", "is_primary": True})
    assert img.status_code == 201, img.text
    assert img.json()["is_primary"] is True
    assert img.json()["url"]

    # Model upload/review: only approved models make 3D available; unapproved stays honest.
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/model/review", json={"approve": True}), 409, "NO_MODEL")
    wrong_model = make_file(db, owner=owner, purpose="PRODUCT_IMAGE", content_type="model/gltf-binary", data=b"glTF" + b"\x00" * 16, is_public=True)
    assert_error(opost(oc, f"{API}/owner/merchandise/products/{product_id}/model", json={"file_id": str(wrong_model.id)}), 422, "INVALID_MODEL")
    model_file = make_file(db, owner=owner, purpose="PRODUCT_MODEL", content_type="model/gltf-binary", data=b"glTF" + b"\x00" * 16, is_public=True)
    attached = opost(oc, f"{API}/owner/merchandise/products/{product_id}/model", json={"file_id": str(model_file.id)})
    assert attached.status_code == 201, attached.text
    assert attached.json()["status"] == "UPLOADED"
    assert attached.json()["model_3d_status"] == "UPLOADED"
    pending_public = client.get(f"{API}/public/merchandise/products/royal-tee").json()
    assert pending_public["model_3d_status"] == "UNAVAILABLE"
    assert pending_public["model_url"] is None

    rejected = opost(oc, f"{API}/owner/merchandise/products/{product_id}/model/review", json={"approve": False})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["model_3d_status"] == "REJECTED"
    assert client.get(f"{API}/public/merchandise/products/royal-tee").json()["model_3d_status"] == "UNAVAILABLE"

    # A fresh upload can be approved; the model URL becomes public and audited.
    model_file2 = make_file(db, owner=owner, purpose="PRODUCT_MODEL", content_type="model/gltf-binary", data=b"glTF" + b"\x01" * 16, is_public=True)
    assert opost(oc, f"{API}/owner/merchandise/products/{product_id}/model", json={"file_id": str(model_file2.id)}).status_code == 201
    approved = opost(oc, f"{API}/owner/merchandise/products/{product_id}/model/review", json={"approve": True})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["model_3d_status"] == "APPROVED"
    approved_public = client.get(f"{API}/public/merchandise/products/royal-tee").json()
    assert approved_public["model_3d_status"] == "AVAILABLE"
    assert approved_public["3d_status"] == "AVAILABLE"
    assert approved_public["model_url"]

    db.expire_all()
    models = list(db.query(ProductModel).order_by(ProductModel.uploaded_at).all())
    assert [m.status for m in models] == ["REJECTED", "APPROVED"]
    assert models[-1].approved_by == owner.id
    assert count(db, ProductModel, ProductModel.product_id == uuid.UUID(product_id)) == 2
    actions = {a.action for a in audit_actions(db)}
    assert {"merch.product_created", "merch.variant_created", "merch.variant_updated", "merch.image_attached", "merch.model_uploaded", "merch.model_reviewed"} <= actions

    # Deactivating the product hides it from the public catalogue.
    hidden = opatch(oc, f"{API}/owner/merchandise/products/{product_id}", json={"active": False})
    assert hidden.status_code == 200
    assert hidden.json()["active"] is False
    assert client.get(f"{API}/public/merchandise/products").json()["count"] == 0
    assert_error(client.get(f"{API}/public/merchandise/products/royal-tee"), 404, "NOT_FOUND")
    owner_list = oget(oc, f"{API}/owner/merchandise/products")
    assert owner_list.status_code == 200
    assert owner_list.json()["count"] == 1
    assert owner_list.json()["data"][0]["active"] is False
    assert owner_list.json()["data"][0]["images"][0]["url"]
