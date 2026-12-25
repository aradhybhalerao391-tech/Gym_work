"""Integration tests for attendance: QR tokens, check-in, self-reports, streaks, leaderboard, manual marks, disputes, analytics (ATT-01..18)."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from helpers import (
    API,
    assert_error,
    audit_actions,
    count,
    make_attendance,
    make_member,
    make_membership,
    make_owner,
    member_login,
    mget,
    mpatch,
    mpost,
    oget,
    opost,
    owner_login,
)
from sqlalchemy import select, update

pytestmark = pytest.mark.integration


def _member_obj(db, payload: dict):
    from rg_db.models import User

    return db.get(User, uuid.UUID(payload["id"]))


def _active_member(client: TestClient, db, *, with_membership: bool = True):
    payload = member_login(client)
    member = _member_obj(db, payload)
    if with_membership:
        make_membership(db, member, status="ACTIVE")
    return payload, member


def _generate_qr(owner_client: TestClient) -> dict:
    resp = opost(owner_client, f"{API}/owner/qr-tokens")
    assert resp.status_code == 201, resp.text
    return resp.json()


def _owner_client(client_factory, db):
    owner, secret = make_owner(db)
    oc = client_factory()
    owner_login(oc, owner, secret)
    return oc, owner, secret


def test_att01_qr_token_stores_only_hashes_and_returns_raw_once(client_factory, db) -> None:
    from rg_db.models import QrToken

    oc, owner, _ = _owner_client(client_factory, db)
    resp = opost(oc, f"{API}/owner/qr-tokens")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    raw = body["qr_payload"]
    short = body["short_code"]
    assert len(raw) >= 40
    assert len(short) == 8
    assert body["ttl_seconds"] == 60
    assert body["expires_at"]

    db.expire_all()
    token = db.get(QrToken, uuid.UUID(body["id"]))
    assert token is not None
    assert token.created_by == owner.id
    assert token.token_hash != raw
    assert token.short_code_hash != short
    assert raw not in token.token_hash and raw not in token.short_code_hash
    assert short not in token.token_hash and short not in token.short_code_hash
    assert len(token.token_hash) == 64 and len(token.short_code_hash) == 64

    # Active endpoint never exposes the raw token or short code.
    active = oget(oc, f"{API}/owner/qr-tokens/active")
    assert active.status_code == 200
    assert active.json()["active"] is True
    assert "qr_payload" not in active.text
    assert "short_code" not in active.text
    assert raw not in active.text
    assert short not in active.text

    audits = audit_actions(db, "attendance.qr_generated")
    assert len(audits) == 1
    assert audits[0].actor_user_id == owner.id
    assert audits[0].after["ttl_seconds"] == 60


def test_att02_generating_new_token_revokes_previous(client_factory, db) -> None:
    from rg_db.models import QrToken

    oc, _, _ = _owner_client(client_factory, db)
    first = _generate_qr(oc)
    second = _generate_qr(oc)

    db.expire_all()
    old = db.get(QrToken, uuid.UUID(first["id"]))
    new = db.get(QrToken, uuid.UUID(second["id"]))
    assert old.revoked_at is not None
    assert new.revoked_at is None

    active = oget(oc, f"{API}/owner/qr-tokens/active")
    assert active.status_code == 200
    assert active.json()["active"] is True
    assert active.json()["expires_at"] is not None


def test_att03_valid_token_with_active_membership_creates_verified_today(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Attendance, QrToken

    oc, _, _ = _owner_client(client_factory, db)
    token = _generate_qr(oc)
    _member_payload, member = _active_member(client, db)

    resp = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["qr_payload"]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["upgraded"] is False
    assert body["first_checkin"] is True
    att = body["attendance"]
    assert att["status"] == "VERIFIED"
    assert att["method"] == "QR"
    assert att["business_date"] == ist_today().isoformat()
    assert body["stats"]["current_streak"] == 1
    assert body["stats"]["verified_total"] == 1

    db.expire_all()
    row = db.get(Attendance, uuid.UUID(att["id"]))
    assert row.member_user_id == member.id
    assert row.business_date == ist_today()
    assert str(row.qr_token_id) == token["id"]
    assert db.get(QrToken, uuid.UUID(token["id"])).revoked_at is None

    today = mget(client, f"{API}/me/attendance/today")
    assert today.status_code == 200
    assert today.json()["attendance"]["id"] == att["id"]
    assert today.json()["stats"]["verified_total"] == 1

    recent = mget(client, f"{API}/me/attendance/recent")
    assert recent.status_code == 200
    assert [a["id"] for a in recent.json()["data"]] == [att["id"]]

    owner_today = oget(oc, f"{API}/owner/attendance/today")
    assert owner_today.status_code == 200
    assert owner_today.json()["counts"]["verified"] == 1
    assert owner_today.json()["counts"]["self_reported"] == 0
    assert owner_today.json()["active_qr_expires_at"] is not None


def test_att04_expired_token_rejected(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Attendance, QrToken

    oc, _, _ = _owner_client(client_factory, db)
    token = _generate_qr(oc)
    _member_payload, member = _active_member(client, db)
    db.execute(
        update(QrToken)
        .where(QrToken.id == uuid.UUID(token["id"]))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db.commit()

    resp = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["qr_payload"]})
    assert_error(resp, 410, "QR_TOKEN_EXPIRED")
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 0


def test_att05_revoked_token_rejected(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Attendance

    oc, _, _ = _owner_client(client_factory, db)
    old = _generate_qr(oc)
    new = _generate_qr(oc)
    _member_payload, member = _active_member(client, db)

    resp = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": old["qr_payload"]})
    assert_error(resp, 410, "QR_TOKEN_REVOKED")
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 0

    ok = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": new["short_code"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["attendance"]["status"] == "VERIFIED"


def test_att06_duplicate_verified_checkin_returns_409_with_existing_record(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Attendance

    oc, _, _ = _owner_client(client_factory, db)
    token = _generate_qr(oc)
    _, member = _active_member(client, db)

    first = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["short_code"]})
    assert first.status_code == 200, first.text
    existing_id = first.json()["attendance"]["id"]

    second = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["qr_payload"]})
    err = assert_error(second, 409, "ALREADY_VERIFIED")
    assert err["details"]["attendance_id"] == existing_id
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 1


def test_att07_member_without_active_membership_gets_403_and_token_stays_usable(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Attendance, QrToken

    oc, _, _ = _owner_client(client_factory, db)
    token = _generate_qr(oc)
    _, member = _active_member(client, db, with_membership=False)

    denied = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["short_code"]})
    err = assert_error(denied, 403, "MEMBERSHIP_INACTIVE")
    assert err["details"]["membership_status"] in ("NONE", "EXPIRED")
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 0

    db.expire_all()
    row = db.get(QrToken, uuid.UUID(token["id"]))
    assert row.revoked_at is None
    assert row.expires_at > datetime.now(UTC)

    # Suspended membership also blocks check-in with a clear status.
    make_membership(db, member, status="SUSPENDED")
    suspended = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["short_code"]})
    err2 = assert_error(suspended, 403, "MEMBERSHIP_INACTIVE")
    assert err2["details"]["membership_status"] == "SUSPENDED"
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 0


def test_att08_short_code_validity_wrong_code_404_and_rate_limit(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Attendance, QrToken

    oc, _, _ = _owner_client(client_factory, db)
    token = _generate_qr(oc)
    _, member = _active_member(client, db)

    wrong = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": "ZZZZ9999"})
    assert_error(wrong, 404, "QR_TOKEN_INVALID")
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 0

    # Short code works (case-insensitive) while the token is valid.
    ok = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["short_code"].lower()})
    assert ok.status_code == 200, ok.text
    assert ok.json()["attendance"]["method"] == "QR"
    assert ok.json()["attendance"]["business_date"] == ist_today().isoformat()

    # A full QR URL with t= parameter is accepted for another active member.
    second_client = client_factory()
    _, _member2 = _active_member(second_client, db)
    url_code = f"https://royal.example/checkin?t={token['qr_payload']}"
    ok2 = mpost(second_client, f"{API}/me/attendance/qr-checkin", json={"code": url_code})
    assert ok2.status_code == 200, ok2.text
    assert ok2.json()["attendance"]["status"] == "VERIFIED"

    # Short code of an expired token no longer works.
    third_client = client_factory()
    _, _member3 = _active_member(third_client, db)
    db.execute(
        update(QrToken)
        .where(QrToken.id == uuid.UUID(token["id"]))
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db.commit()
    expired = mpost(third_client, f"{API}/me/attendance/qr-checkin", json={"code": token["short_code"]})
    assert_error(expired, 410, "QR_TOKEN_EXPIRED")

    # Per-member check-in rate limit: 12 attempts per 60s, 13th gets 429.
    fourth_client = client_factory()
    _active_member(fourth_client, db)
    for _ in range(12):
        attempt = mpost(fourth_client, f"{API}/me/attendance/qr-checkin", json={"code": "ZZZZ9999"})
        assert_error(attempt, 404, "QR_TOKEN_INVALID")
    limited = mpost(fourth_client, f"{API}/me/attendance/qr-checkin", json={"code": "ZZZZ9999"})
    assert_error(limited, 429, "RATE_LIMITED")
    assert "retry-after" in limited.headers


def test_att09_self_report_requires_today_prompt_owned_by_member(client: TestClient, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import SelfReportPrompt

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)

    no_prompt = mpost(
        client,
        f"{API}/me/attendance/self-report",
        json={"prompt_id": str(uuid.uuid4()), "response": "YES"},
    )
    assert_error(no_prompt, 404, "NOT_FOUND")

    other = make_member(db)
    other_prompt = SelfReportPrompt(member_user_id=other.id, business_date=ist_today())
    db.add(other_prompt)
    db.commit()
    foreign = mpost(
        client,
        f"{API}/me/attendance/self-report",
        json={"prompt_id": str(other_prompt.id), "response": "YES"},
    )
    assert_error(foreign, 404, "NOT_FOUND")

    stale = SelfReportPrompt(member_user_id=member.id, business_date=ist_today() - timedelta(days=1))
    db.add(stale)
    db.commit()
    expired = mpost(
        client,
        f"{API}/me/attendance/self-report",
        json={"prompt_id": str(stale.id), "response": "YES"},
    )
    assert_error(expired, 409, "PROMPT_EXPIRED")


def test_att10_prompt_job_runs_only_after_cutoff_for_active_without_verified_and_is_idempotent(db) -> None:
    from app.services import attendance as att
    from app.timeutil import ist_today
    from rg_db.models import SelfReportPrompt

    today = ist_today()
    active = make_member(db, full_name="Active Member")
    make_membership(db, active, status="ACTIVE")
    verified = make_member(db, full_name="Verified Member")
    make_membership(db, verified, status="ACTIVE")
    make_attendance(db, verified, day=today, status="VERIFIED")
    self_rep = make_member(db, full_name="Self Reported Member")
    make_membership(db, self_rep, status="ACTIVE")
    make_attendance(db, self_rep, day=today, status="SELF_REPORTED", method="SELF_REPORT")
    expired = make_member(db, full_name="Expired Member")
    make_membership(db, expired, status="ACTIVE", starts_on=today - timedelta(days=40), ends_on=today - timedelta(days=1))
    suspended = make_member(db, full_name="Suspended Member")
    make_membership(db, suspended, status="SUSPENDED")
    no_membership = make_member(db, full_name="No Membership")

    before_cutoff = datetime(today.year, today.month, today.day, 14, 29, 0, tzinfo=UTC)  # 19:59 IST
    assert att.ensure_self_report_prompts(db, before_cutoff) == 0
    assert count(db, SelfReportPrompt) == 0

    at_cutoff = datetime(today.year, today.month, today.day, 14, 30, 0, tzinfo=UTC)  # 20:00 IST
    created = att.ensure_self_report_prompts(db, at_cutoff)
    db.commit()
    assert created == 2
    assert count(db, SelfReportPrompt) == 2
    member_ids = {p.member_user_id for p in db.scalars(select(SelfReportPrompt)).all()}
    assert member_ids == {active.id, self_rep.id}
    assert verified.id not in member_ids
    assert expired.id not in member_ids
    assert suspended.id not in member_ids
    assert no_membership.id not in member_ids
    # Re-running the job is idempotent.
    assert att.ensure_self_report_prompts(db, at_cutoff) == 0
    assert count(db, SelfReportPrompt) == 2


def _make_prompt(db, member, day=None) -> object:
    from app.timeutil import ist_today
    from rg_db.models import SelfReportPrompt

    prompt = SelfReportPrompt(member_user_id=member.id, business_date=day or ist_today())
    db.add(prompt)
    db.commit()
    return prompt


def test_att11_self_report_yes_is_self_reported_never_verified_and_no_records_nothing(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Attendance

    payload = member_login(client)
    member = _member_obj(db, payload)
    prompt = _make_prompt(db, member)

    today = mget(client, f"{API}/me/attendance/today")
    assert today.status_code == 200
    assert today.json()["prompt"]["id"] == str(prompt.id)
    assert today.json()["prompt"]["response"] is None
    assert today.json()["prompt"]["question"] == "Did you visit the gym today?"

    yes = mpost(client, f"{API}/me/attendance/self-report", json={"prompt_id": str(prompt.id), "response": "YES"})
    assert yes.status_code == 200, yes.text
    body = yes.json()
    assert body["idempotent"] is False
    assert "does not count as a verified gym visit" in body["notice"]
    att = body["attendance"]
    assert att["status"] == "SELF_REPORTED"
    assert att["method"] == "SELF_REPORT"
    assert att["business_date"] == ist_today().isoformat()
    assert att["notes"] and "not verified" in att["notes"].lower()

    db.expire_all()
    row = db.get(Attendance, uuid.UUID(att["id"]))
    assert row.status == "SELF_REPORTED"
    assert count(db, Attendance, Attendance.member_user_id == member.id, Attendance.status == "VERIFIED") == 0

    streak = mget(client, f"{API}/me/attendance/streak")
    assert streak.status_code == 200
    assert streak.json()["verified_total"] == 0
    assert streak.json()["current_streak"] == 0
    assert streak.json()["month_self_reported"] == 1

    today_view = mget(client, f"{API}/me/attendance/today")
    assert today_view.json()["attendance"]["status"] == "SELF_REPORTED"

    # NO answer creates no attendance row and records the response.
    no_client = client_factory()
    no_payload = member_login(no_client)
    no_member = _member_obj(db, no_payload)
    no_prompt = _make_prompt(db, no_member)
    no = mpost(no_client, f"{API}/me/attendance/self-report", json={"prompt_id": str(no_prompt.id), "response": "NO"})
    assert no.status_code == 200, no.text
    assert no.json()["attendance"] is None
    assert "nothing recorded" in no.json()["notice"].lower()
    db.expire_all()
    assert count(db, Attendance, Attendance.member_user_id == no_member.id) == 0
    state = mget(no_client, f"{API}/me/attendance/today").json()
    assert state["prompt"]["response"] == "NO"
    assert state["attendance"] is None


def test_att12_self_report_repeat_is_idempotent_and_changing_answer_is_409(client: TestClient, db) -> None:
    from rg_db.models import Attendance

    payload = member_login(client)
    member = _member_obj(db, payload)
    prompt = _make_prompt(db, member)

    first = mpost(client, f"{API}/me/attendance/self-report", json={"prompt_id": str(prompt.id), "response": "YES"})
    assert first.status_code == 200
    assert first.json()["idempotent"] is False
    attendance_id = first.json()["attendance"]["id"]

    repeat = mpost(client, f"{API}/me/attendance/self-report", json={"prompt_id": str(prompt.id), "response": "YES"})
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["idempotent"] is True
    assert repeat.json()["attendance"]["id"] == attendance_id
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 1

    change = mpost(client, f"{API}/me/attendance/self-report", json={"prompt_id": str(prompt.id), "response": "NO"})
    assert_error(change, 409, "SELF_REPORT_ALREADY_ANSWERED")
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 1


def test_att13_valid_qr_upgrades_self_report_to_verified_with_audit(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Attendance

    oc, _, _ = _owner_client(client_factory, db)
    _payload, member = _active_member(client, db)
    prompt = _make_prompt(db, member)
    reported = mpost(client, f"{API}/me/attendance/self-report", json={"prompt_id": str(prompt.id), "response": "YES"})
    assert reported.status_code == 200
    assert reported.json()["attendance"]["status"] == "SELF_REPORTED"
    attendance_id = reported.json()["attendance"]["id"]

    token = _generate_qr(oc)
    upgraded = mpost(client, f"{API}/me/attendance/qr-checkin", json={"code": token["short_code"]})
    assert upgraded.status_code == 200, upgraded.text
    body = upgraded.json()
    assert body["upgraded"] is True
    assert body["first_checkin"] is False
    att = body["attendance"]
    assert att["id"] == attendance_id
    assert att["status"] == "VERIFIED"
    assert att["method"] == "QR"
    assert body["stats"]["current_streak"] == 1
    assert body["stats"]["verified_total"] == 1

    db.expire_all()
    row = db.get(Attendance, uuid.UUID(attendance_id))
    assert row.status == "VERIFIED"
    assert row.method == "QR"
    assert row.notes and "Upgraded from SELF_REPORTED" in row.notes
    assert count(db, Attendance, Attendance.member_user_id == member.id) == 1

    audits = audit_actions(db, "attendance.upgraded_to_verified")
    assert len(audits) == 1
    assert audits[0].actor_user_id == member.id
    assert audits[0].before == {"status": "SELF_REPORTED"}
    assert audits[0].after == {"status": "VERIFIED", "method": "QR"}


def test_att14_streak_counts_verified_days_only(client: TestClient, db) -> None:
    from app.timeutil import ist_today

    payload = member_login(client)
    member = _member_obj(db, payload)
    today = ist_today()
    make_attendance(db, member, day=today - timedelta(days=1), status="VERIFIED")
    make_attendance(db, member, day=today - timedelta(days=2), status="VERIFIED")
    make_attendance(db, member, day=today - timedelta(days=3), status="VERIFIED")
    make_attendance(db, member, day=today - timedelta(days=4), status="SELF_REPORTED", method="SELF_REPORT")
    make_attendance(db, member, day=today - timedelta(days=5), status="REJECTED", method="SELF_REPORT")
    make_attendance(db, member, day=today - timedelta(days=6), status="PENDING", method="MANUAL")

    streak = mget(client, f"{API}/me/attendance/streak")
    assert streak.status_code == 200
    body = streak.json()
    assert body["current_streak"] == 3
    assert body["longest_streak"] == 3
    assert body["verified_total"] == 3
    assert "VERIFIED" in body["note"]
    assert "verified_dates" not in body
    month_start = today.replace(day=1)
    expected_month_verified = sum(1 for d in (1, 2, 3) if today - timedelta(days=d) >= month_start)
    assert body["month_verified"] == expected_month_verified
    assert body["month_self_reported"] == (1 if today - timedelta(days=4) >= month_start else 0)

    today_view = mget(client, f"{API}/me/attendance/today")
    assert today_view.status_code == 200
    assert today_view.json()["stats"]["verified_total"] == 3
    assert today_view.json()["stats"]["current_streak"] == 3

    calendar = mget(client, f"{API}/me/attendance/calendar", params={"year": today.year, "month": today.month})
    assert calendar.status_code == 200
    days = {d["date"]: d for d in calendar.json()["days"]}
    assert days[(today - timedelta(days=1)).isoformat()]["status"] == "VERIFIED"
    assert days[(today - timedelta(days=4)).isoformat()]["status"] == "SELF_REPORTED"
    assert calendar.json()["stats"]["verified_total"] == 3

    ranged = mget(client, f"{API}/me/attendance", params={"from": (today - timedelta(days=7)).isoformat(), "to": today.isoformat()})
    assert ranged.status_code == 200
    assert len(ranged.json()["data"]) == 6
    assert ranged.json()["counts"]["VERIFIED"] == 3
    assert ranged.json()["counts"]["SELF_REPORTED"] == 1


def test_att15_leaderboard_opt_in_only_verified_days_deterministic_ties(client: TestClient, db) -> None:
    from app.timeutil import ist_today

    today = ist_today()
    week_start = today - timedelta(days=today.weekday())
    alice = make_member(db, full_name="Alice", profile={"leaderboard_opt_in": True, "leaderboard_name": "Aarav"})
    bob = make_member(db, full_name="Bob", profile={"leaderboard_opt_in": True, "leaderboard_name": "Bhavna"})
    carol = make_member(db, full_name="Carol", profile={"leaderboard_opt_in": False, "leaderboard_name": "Carol"})
    dev = make_member(db, full_name="Dev", profile={"leaderboard_opt_in": True, "leaderboard_name": "Dev"})

    make_attendance(db, alice, day=week_start, status="VERIFIED")
    # Self-reported visits must never add to leaderboard counts.
    self_day = today if today != week_start else week_start - timedelta(days=1)
    make_attendance(db, alice, day=self_day, status="SELF_REPORTED", method="SELF_REPORT")
    make_attendance(db, bob, day=week_start, status="VERIFIED")
    make_attendance(db, carol, day=week_start, status="VERIFIED")
    if today != week_start:
        make_attendance(db, carol, day=today, status="VERIFIED")
    make_attendance(db, dev, day=week_start - timedelta(days=1), status="VERIFIED")

    member_login(client)
    resp = mget(client, f"{API}/me/leaderboard", params={"period": "week"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["period"] == "week"
    assert body["starts_on"] == week_start.isoformat()
    assert body["ends_on"] == today.isoformat()
    assert body["total_opted_in"] == 3
    entries = body["entries"]
    assert [e["display_name"] for e in entries] == ["Aarav", "Bhavna", "Dev"]
    assert [e["verified_days"] for e in entries] == [1, 1, 0]
    assert [e["rank"] for e in entries] == [1, 2, 3]
    assert all(e["member_user_id"] != str(carol.id) for e in entries)
    assert entries[0]["member_user_id"] == str(alice.id)
    assert entries[1]["member_user_id"] == str(bob.id)
    assert entries[2]["member_user_id"] == str(dev.id)
    assert body["me"] == {"opt_in": False, "display_name": None}

    # Repeating the request produces the same deterministic order.
    again = mget(client, f"{API}/me/leaderboard", params={"period": "week"})
    assert again.status_code == 200
    assert again.json()["entries"] == entries

    # Preferences require a non-identifying display name before opting in.
    no_name = mpatch(client, f"{API}/me/profile/preferences", json={"leaderboard_opt_in": True})
    assert_error(no_name, 422, "LEADERBOARD_NAME_REQUIRED")
    me_profile = mget(client, f"{API}/me/profile").json()
    identifying = mpatch(client, f"{API}/me/profile/preferences", json={"leaderboard_name": me_profile["phone"]})
    assert_error(identifying, 422, "INVALID_LEADERBOARD_NAME")
    opted_in = mpatch(
        client,
        f"{API}/me/profile/preferences",
        json={"leaderboard_name": "Test Trainer", "leaderboard_opt_in": True},
    )
    assert opted_in.status_code == 200, opted_in.text
    assert opted_in.json()["leaderboard_opt_in"] is True
    assert opted_in.json()["leaderboard_name"] == "Test Trainer"


def test_att16_owner_manual_verify_reject_requires_note_and_is_audited(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Attendance, FileObject

    oc, owner, _ = _owner_client(client_factory, db)
    today = ist_today()
    target = make_member(db, full_name="Manual Target")
    self_member = make_member(db, full_name="Self Reporter")
    self_row = make_attendance(db, self_member, day=today, status="SELF_REPORTED", method="SELF_REPORT", notes="Self-reported via app — not verified at the gym")
    verified_member = make_member(db, full_name="Verified Member")
    make_attendance(db, verified_member, day=today, status="VERIFIED")

    blank = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(target.id), "note": "   ", "action": "VERIFY"},
    )
    assert_error(blank, 422, "NOTE_REQUIRED")

    future = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(target.id), "business_date": (today + timedelta(days=1)).isoformat(), "note": "Future visit", "action": "VERIFY"},
    )
    assert_error(future, 422, "INVALID_DATE")

    short = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(target.id), "note": "ok", "action": "VERIFY"},
    )
    assert short.status_code == 422

    verified = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(target.id), "note": "Front desk confirmed", "action": "VERIFY"},
    )
    assert verified.status_code == 200, verified.text
    att = verified.json()["attendance"]
    assert att["status"] == "VERIFIED"
    assert att["method"] == "MANUAL"
    assert verified.json()["upgraded"] is False
    db.expire_all()
    row = db.get(Attendance, uuid.UUID(att["id"]))
    assert row.verified_by == owner.id
    assert row.notes == "Front desk confirmed"

    duplicate = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(target.id), "note": "Second attempt", "action": "VERIFY"},
    )
    assert_error(duplicate, 409, "ALREADY_VERIFIED")

    reject_verified = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(verified_member.id), "note": "Trying to reject", "action": "REJECT"},
    )
    assert_error(reject_verified, 409, "ALREADY_VERIFIED")

    reject_missing = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(target.id), "business_date": (today - timedelta(days=2)).isoformat(), "note": "No record", "action": "REJECT"},
    )
    assert_error(reject_missing, 404, "NOT_FOUND")

    rejected = opost(
        oc,
        f"{API}/owner/attendance",
        json={"member_user_id": str(self_member.id), "note": "Not seen at gym", "action": "REJECT"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["attendance"]["status"] == "REJECTED"

    # Verify/reject by attendance id endpoints enforce note/reason.
    no_note = opost(oc, f"{API}/owner/attendance/{self_row.id}/verify", json={"note": "  "})
    assert_error(no_note, 422, "NOTE_REQUIRED")
    upgraded = opost(oc, f"{API}/owner/attendance/{self_row.id}/verify", json={"note": "Confirmed after review"})
    assert upgraded.status_code == 200, upgraded.text
    assert upgraded.json()["attendance"]["status"] == "VERIFIED"
    assert upgraded.json()["upgraded"] is True

    another_self = make_member(db, full_name="Reject By Id")
    another_row = make_attendance(db, another_self, day=today - timedelta(days=1), status="SELF_REPORTED", method="SELF_REPORT")
    no_reason = opost(oc, f"{API}/owner/attendance/{another_row.id}/reject", json={"reason": " "})
    assert_error(no_reason, 422, "NOTE_REQUIRED")
    rejected_by_id = opost(oc, f"{API}/owner/attendance/{another_row.id}/reject", json={"reason": "No entry log"})
    assert rejected_by_id.status_code == 200, rejected_by_id.text
    assert rejected_by_id.json()["attendance"]["status"] == "REJECTED"

    manual_audits = audit_actions(db, "attendance.manual_verified")
    assert len(manual_audits) == 2
    assert all(a.actor_user_id == owner.id for a in manual_audits)
    assert {a.reason for a in manual_audits} == {"Front desk confirmed", "Confirmed after review"}
    reject_audits = audit_actions(db, "attendance.rejected")
    assert len(reject_audits) == 2
    assert {a.reason for a in reject_audits} == {"Not seen at gym", "No entry log"}
    assert all(a.before and a.after for a in reject_audits)

    # Export labels self-reported rows and writes an audit + private file.
    export_member = make_member(db, full_name="Export Self")
    make_attendance(db, export_member, day=today, status="SELF_REPORTED", method="SELF_REPORT")
    export = oget(oc, f"{API}/owner/attendance/export.csv", params={"from": today.isoformat(), "to": today.isoformat()})
    assert export.status_code == 202, export.text
    exp_body = export.json()
    assert exp_body["rows"] >= 2
    assert "never counted as verified" in exp_body["note"].lower()
    export_url = urlparse(exp_body["url"])
    csv_resp = oc.get(f"{export_url.path}?{export_url.query}")
    assert csv_resp.status_code == 200, csv_resp.text
    csv_text = csv_resp.content.decode("utf-8")
    assert "Self-reported (not verified)" in csv_text
    assert "VERIFIED" in csv_text
    db.expire_all()
    export_file = db.get(FileObject, uuid.UUID(exp_body["file_id"]))
    assert export_file.purpose == "EXPORT"
    assert export_file.is_public is False
    assert len(audit_actions(db, "attendance.exported")) == 1


def test_att17_self_reported_excluded_from_verified_analytics_and_forecast_training(client: TestClient, client_factory, db) -> None:
    import crowd
    from app.timeutil import ist_today

    oc, _, _ = _owner_client(client_factory, db)
    today = ist_today()
    verified_member = make_member(db, full_name="Verified")
    self_member = make_member(db, full_name="Self Reporter")
    make_attendance(db, verified_member, day=today, status="VERIFIED", checked_in_at=datetime.now(UTC))
    make_attendance(db, self_member, day=today, status="SELF_REPORTED", method="SELF_REPORT")

    analytics = oget(
        oc,
        f"{API}/owner/analytics/attendance",
        params={"range": "custom", "from": today.isoformat(), "to": today.isoformat()},
    )
    assert analytics.status_code == 200, analytics.text
    body = analytics.json()
    assert body["verified"] == 1
    assert body["self_reported"] == 1
    assert body["total"] == 2
    assert body["verified_share"] == 0.5
    assert body["by_day"] == [{"date": today.isoformat(), "verified": 1, "self_reported": 1, "total": 2}]
    assert "never counted as verified" in body["note"].lower()

    forecast = oget(oc, f"{API}/owner/forecast")
    assert forecast.status_code == 200, forecast.text
    f_body = forecast.json()
    assert f_body["status"] == "NO_MODEL"
    assert f_body["data_sufficiency"]["available"]["records"] == 1
    assert f_body["predictions"] == []
    # Training-data loader reads VERIFIED rows only.
    assert crowd.data_sufficiency(db, 8, 500)["available"]["records"] == 1

    actuals = oget(oc, f"{API}/owner/forecast/actuals", params={"from": today.isoformat(), "to": today.isoformat()})
    assert actuals.status_code == 200
    assert actuals.json()["total_verified"] == 1
    assert actuals.json()["daily"] == [{"date": today.isoformat(), "verified": 1}]
    assert "Self-reported entries are excluded" in actuals.json()["note"]

    train = opost(oc, f"{API}/owner/forecast/train", headers={"Idempotency-Key": "att17-train"})
    assert train.status_code == 202, train.text
    assert train.json()["status"] == "INSUFFICIENT_DATA"
    assert train.json()["data_sufficiency"]["available"]["records"] == 1


def test_att18_concurrent_checkins_create_one_verified_row_and_one_409(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today
    from rg_db.models import Attendance

    oc, _, _ = _owner_client(client_factory, db)
    token = _generate_qr(oc)
    _, member = _active_member(client, db)

    second = client_factory()
    second.cookies.update(client.cookies)

    barrier = threading.Barrier(2)

    def checkin(c: TestClient):
        barrier.wait(timeout=10)
        return mpost(c, f"{API}/me/attendance/qr-checkin", json={"code": token["qr_payload"]})

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(checkin, client)
        f2 = pool.submit(checkin, second)
        results = [f1.result(timeout=30), f2.result(timeout=30)]

    statuses = sorted(r.status_code for r in results)
    assert statuses == [200, 409], [r.text for r in results]
    ok = next(r for r in results if r.status_code == 200)
    conflict = next(r for r in results if r.status_code == 409)
    assert ok.json()["attendance"]["status"] == "VERIFIED"
    err = assert_error(conflict, 409, "ALREADY_VERIFIED")
    assert err["details"]["attendance_id"] == ok.json()["attendance"]["id"]

    db.expire_all()
    rows = db.scalars(
        select(Attendance).where(Attendance.member_user_id == member.id, Attendance.business_date == ist_today())
    ).all()
    assert len(rows) == 1
    assert rows[0].status == "VERIFIED"
