"""Integration tests for member OTP auth, sessions, CSRF and owner password+TOTP (AUTH-01..17)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pyotp
import pytest
import redis
import time_machine
from fastapi.testclient import TestClient
from helpers import (
    API,
    FIXED_OTP,
    MEMBER_ORIGIN,
    OWNER_ORIGIN,
    assert_error,
    count,
    make_member,
    make_membership,
    make_owner,
    member_login,
    member_otp_request,
    new_phone,
    oget,
    opost,
    owner_login,
    owner_reauth,
)
from sqlalchemy import select, update

pytestmark = pytest.mark.integration


def _redis(settings) -> redis.Redis:
    return redis.Redis.from_url(settings.redis_url, protocol=2)


def _member_headers(origin: str = MEMBER_ORIGIN, csrf: str | None = None) -> dict[str, str]:
    headers = {"Origin": origin}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return headers


def test_auth01_otp_request_uniform_for_known_and_unknown_phone(client: TestClient, db) -> None:
    known = make_member(db, phone="+91" + new_phone())
    unknown = new_phone()

    first = member_otp_request(client, known.phone, "Known Member")
    second = member_otp_request(client, unknown, "Unknown Member")
    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json() == second.json()
    assert set(first.json()) == {"message", "resend_after", "expires_in"}
    assert "dev_notice" not in first.json()


def test_auth02_otp_stored_hashed_and_never_returned(client: TestClient, db, settings) -> None:
    from rg_db.models import OtpChallenge

    phone = new_phone()
    response = member_otp_request(client, phone, "Hash Check")
    assert response.status_code == 202
    assert FIXED_OTP not in response.text

    row = db.scalar(select(OtpChallenge).where(OtpChallenge.phone == f"+91{phone}"))
    assert row is not None
    assert row.code_hash != FIXED_OTP
    assert FIXED_OTP not in row.code_hash
    assert row.code_hash.startswith("$argon2id$")


def test_auth03_expired_otp_rejected(client: TestClient, db, settings) -> None:
    from rg_db.models import OtpChallenge

    phone = new_phone()
    assert member_otp_request(client, phone, "Expired").status_code == 202
    row = db.scalar(select(OtpChallenge).where(OtpChallenge.phone == f"+91{phone}"))
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    r = client.post(f"{API}/auth/member/otp/verify", json={"phone": phone, "code": FIXED_OTP}, headers=_member_headers())
    assert_error(r, 401, "OTP_EXPIRED")
    assert client.cookies.get("rg_member_session") is None


def test_auth04_consumed_otp_rejected(client: TestClient, db) -> None:
    phone = new_phone()
    member_login(client, phone=phone, full_name="Replay Check")
    assert client.cookies.get("rg_member_session")

    other = TestClient(client.app)
    replay = other.post(f"{API}/auth/member/otp/verify", json={"phone": phone, "code": FIXED_OTP}, headers=_member_headers())
    assert_error(replay, 401, "OTP_INVALID")
    assert other.cookies.get("rg_member_session") is None
    other.close()


def test_auth05_five_wrong_attempts_lock_challenge(client: TestClient, db) -> None:
    phone = new_phone()
    assert member_otp_request(client, phone, "Locked").status_code == 202
    for attempt in range(5):
        r = client.post(f"{API}/auth/member/otp/verify", json={"phone": phone, "code": "000000"}, headers=_member_headers())
        assert r.status_code == 401
        if attempt < 4:
            assert r.json()["error"]["code"] == "OTP_INVALID"
            assert r.json()["error"]["details"]["attempts_left"] == 4 - attempt
        else:
            assert_error(r, 401, "OTP_ATTEMPTS_EXCEEDED")

    locked = client.post(f"{API}/auth/member/otp/verify", json={"phone": phone, "code": FIXED_OTP}, headers=_member_headers())
    assert_error(locked, 401, "OTP_ATTEMPTS_EXCEEDED")
    assert client.cookies.get("rg_member_session") is None


def test_auth06_resend_before_cooldown_does_not_create_new_challenge(client: TestClient, db) -> None:
    from rg_db.models import OtpChallenge

    phone = new_phone()
    assert member_otp_request(client, phone, "Cooldown").status_code == 202
    again = member_otp_request(client, phone, "Cooldown")
    assert_error(again, 429, "RATE_LIMITED")
    assert again.headers.get("Retry-After")
    assert count(db, OtpChallenge, OtpChallenge.phone == f"+91{phone}") == 1


def test_auth07_per_phone_and_per_ip_limits(client: TestClient, db, settings) -> None:
    phone = new_phone()
    r = _redis(settings)
    for _ in range(5):
        r.delete(f"rg:cd:otp:+91{phone}")
        assert member_otp_request(client, phone, "Phone Limit").status_code == 202
    r.delete(f"rg:cd:otp:+91{phone}")
    limited = member_otp_request(client, phone, "Phone Limit")
    assert_error(limited, 429, "RATE_LIMITED")

    ip = "203.0.113.77"
    headers = {"X-Forwarded-For": ip}
    for i in range(20):
        candidate = new_phone()
        resp = client.post(
            f"{API}/auth/member/otp/request",
            json={"phone": candidate},
            headers=_member_headers() | headers,
        )
        assert resp.status_code == 202, (i, resp.text)
    blocked = client.post(
        f"{API}/auth/member/otp/request",
        json={"phone": new_phone()},
        headers=_member_headers() | headers,
    )
    assert_error(blocked, 429, "RATE_LIMITED")


def test_auth08_new_phone_without_name_requires_profile_and_creates_nothing(client: TestClient, db) -> None:
    from rg_db.models import Session as AuthSession
    from rg_db.models import User

    phone = new_phone()
    assert member_otp_request(client, phone, None).status_code == 202
    r = client.post(f"{API}/auth/member/otp/verify", json={"phone": phone, "code": FIXED_OTP}, headers=_member_headers())
    assert_error(r, 409, "PROFILE_REQUIRED")
    assert r.json()["error"]["details"]["fields"] == ["full_name"]
    assert client.cookies.get("rg_member_session") is None
    assert count(db, User, User.phone == f"+91{phone}") == 0
    assert count(db, AuthSession) == 0


def test_auth09_new_phone_with_name_creates_member_and_secure_session(client: TestClient, db, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from rg_db.models import MemberProfile, User
    from rg_db.models import Session as AuthSession

    monkeypatch.setattr(settings, "cookie_secure", True)
    phone = new_phone()
    r = client.post(
        f"{API}/auth/member/otp/request",
        json={"phone": phone, "full_name": "New Member"},
        headers=_member_headers(),
    )
    assert r.status_code == 202
    verified = client.post(f"{API}/auth/member/otp/verify", json={"phone": phone, "code": FIXED_OTP}, headers=_member_headers())
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["is_new_user"] is True
    assert body["user"]["role"] == "MEMBER"
    assert body["user"]["phone"] == f"+91{phone}"
    assert body["has_profile"] is True

    user = db.scalar(select(User).where(User.phone == f"+91{phone}"))
    assert user is not None and user.role == "MEMBER"
    assert db.get(MemberProfile, user.id) is not None
    session = db.scalar(select(AuthSession).where(AuthSession.user_id == user.id))
    assert session is not None and session.audience == "MEMBER" and session.revoked_at is None

    set_cookies = verified.headers.get_list("set-cookie")
    session_cookie = next(c for c in set_cookies if c.startswith("rg_member_session="))
    csrf_cookie = next(c for c in set_cookies if c.startswith("rg_member_csrf="))
    assert "HttpOnly" in session_cookie
    assert "Secure" in session_cookie
    assert "SameSite=lax" in session_cookie or "samesite=lax" in session_cookie.lower()
    assert "HttpOnly" not in csrf_cookie
    assert "Secure" in csrf_cookie
    # Raw session token is never stored; only its SHA-256 hash is.
    raw = client.cookies.get("rg_member_session")
    assert raw and raw != session.token_hash


def test_auth10_cross_audience_cookies_rejected(client: TestClient, client_factory, db) -> None:
    member_login(client)
    member_on_owner = oget(client, f"{API}/owner/dashboard/summary")
    assert_error(member_on_owner, 403, "FORBIDDEN")
    assert_error(oget(client, f"{API}/owner/members"), 403, "FORBIDDEN")

    owner, secret = make_owner(db)
    owner_client = client_factory()
    owner_login(owner_client, owner, secret)
    owner_on_member = owner_client.get(f"{API}/me/profile", headers={"Origin": OWNER_ORIGIN})
    assert_error(owner_on_member, 403, "FORBIDDEN")
    owner_on_member_session = owner_client.get(f"{API}/auth/member/session", headers={"Origin": OWNER_ORIGIN})
    assert_error(owner_on_member_session, 403, "FORBIDDEN")


def test_auth11_csrf_and_origin_enforced_on_member_mutations(client: TestClient, db) -> None:
    member_login(client)
    csrf = client.cookies.get("rg_member_csrf")
    assert csrf

    missing = client.patch(f"{API}/me/profile", json={"full_name": "Changed Name"}, headers={"Origin": MEMBER_ORIGIN})
    assert_error(missing, 403, "CSRF_FAILED")

    wrong = client.patch(
        f"{API}/me/profile",
        json={"full_name": "Changed Name"},
        headers={"Origin": MEMBER_ORIGIN, "X-CSRF-Token": "wrong-token"},
    )
    assert_error(wrong, 403, "CSRF_FAILED")

    bad_origin = client.patch(
        f"{API}/me/profile",
        json={"full_name": "Changed Name"},
        headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf},
    )
    assert_error(bad_origin, 403, "ORIGIN_NOT_ALLOWED")

    ok = client.patch(
        f"{API}/me/profile",
        json={"full_name": "Changed Name"},
        headers={"Origin": MEMBER_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    assert ok.json()["full_name"] == "Changed Name"


def test_auth12_logout_and_revoke_all_invalidate_sessions(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Session as AuthSession

    member_login(client)
    raw = client.cookies.get("rg_member_session")
    assert raw
    csrf = client.cookies.get("rg_member_csrf")
    assert client.post(f"{API}/auth/member/logout", headers={"Origin": MEMBER_ORIGIN, "X-CSRF-Token": csrf}).status_code == 204

    replay = client_factory()
    replay.cookies.set("rg_member_session", raw)
    assert_error(replay.get(f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")

    # Fresh login, then create a second session for the same member directly in the DB.
    second_client = client_factory()
    member2 = member_login(second_client)
    from app.db import get_session_factory
    from app.deps import create_session
    from rg_db.models import User
    from starlette.requests import Request

    session = get_session_factory()()
    user = session.get(User, member2["id"])
    fake_request = Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 5000), "server": ("testserver", 80), "scheme": "http", "query_string": b""})
    _other_session, other_raw, _ = create_session(session, user, "MEMBER", fake_request)
    session.commit()
    session.close()

    other_client = client_factory()
    other_client.cookies.set("rg_member_session", other_raw)
    assert other_client.get(f"{API}/auth/member/session").status_code == 200

    csrf2 = second_client.cookies.get("rg_member_csrf")
    revoked = second_client.post(f"{API}/me/sessions/revoke-all", headers={"Origin": MEMBER_ORIGIN, "X-CSRF-Token": csrf2})
    assert revoked.status_code == 204
    assert_error(second_client.get(f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")
    assert_error(other_client.get(f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")

    # Revoking one specific session by id (listed under /auth/member/sessions) keeps the current one.
    third = client_factory()
    third_user = member_login(third)
    third_csrf = third.cookies.get("rg_member_csrf")
    listed = third.get(f"{API}/auth/member/sessions", headers={"Origin": MEMBER_ORIGIN})
    assert listed.status_code == 200
    ids = [s["id"] for s in listed.json()["data"]]
    assert len(ids) >= 1
    # Create another live session to revoke.
    session = get_session_factory()()
    user3 = session.get(User, third_user["id"])
    extra, _, _ = create_session(session, user3, "MEMBER", fake_request)
    session.commit()
    extra_id = extra.id
    session.close()
    deleted = third.delete(f"{API}/me/sessions/{extra_id}", headers={"Origin": MEMBER_ORIGIN, "X-CSRF-Token": third_csrf})
    assert deleted.status_code == 204
    db.expire_all()
    assert db.get(AuthSession, extra_id).revoked_at is not None

    # Revoking a session belonging to another member returns 404.
    stranger = make_member(db)
    session = get_session_factory()()
    stranger_row, _, _ = create_session(session, session.get(User, stranger.id), "MEMBER", fake_request)
    session.commit()
    stranger_session_id = stranger_row.id
    session.close()
    cross = third.delete(f"{API}/me/sessions/{stranger_session_id}", headers={"Origin": MEMBER_ORIGIN, "X-CSRF-Token": third_csrf})
    assert_error(cross, 404, "NOT_FOUND")
    db.expire_all()
    assert db.get(AuthSession, stranger_session_id).revoked_at is None


def test_auth13_session_idle_and_absolute_expiry_enforced(client: TestClient, db) -> None:
    from rg_db.models import Session as AuthSession

    member = member_login(client)
    row = db.scalar(select(AuthSession).where(AuthSession.user_id == member["id"], AuthSession.revoked_at.is_(None)))
    assert row is not None

    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert_error(client.get(f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")

    # Fresh session: absolute expiry in the past denies even though idle expiry is in the future.
    fresh = TestClient(client.app)
    member2 = member_login(fresh)
    row2 = db.scalar(select(AuthSession).where(AuthSession.user_id == member2["id"], AuthSession.revoked_at.is_(None)))
    row2.expires_at = datetime.now(UTC) + timedelta(days=1)
    row2.absolute_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert_error(fresh.get(f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")
    fresh.close()


def test_auth14_owner_login_requires_password_then_totp(client: TestClient, db) -> None:
    owner, secret = make_owner(db)
    wrong = opost(client, f"{API}/auth/owner/login", json={"email": owner.email, "password": "WrongPassword!1"})
    assert_error(wrong, 401, "INVALID_CREDENTIALS")

    first = opost(client, f"{API}/auth/owner/login", json={"email": owner.email, "password": "OwnerPass!2026"})
    assert first.status_code == 200
    body = first.json()
    assert body["mfa_required"] is True
    assert body["challenge_token"]
    assert body["totp_enrollment"] is None
    assert client.cookies.get("rg_owner_session") is None
    assert_error(client.get(f"{API}/auth/owner/session", headers={"Origin": OWNER_ORIGIN}), 401, "UNAUTHENTICATED")

    bad_code = opost(client, f"{API}/auth/owner/login/totp", json={"challenge_token": body["challenge_token"], "code": "000000"})
    assert_error(bad_code, 401, "INVALID_TOTP")
    assert client.cookies.get("rg_owner_session") is None

    code = pyotp.TOTP(secret).now()
    good = opost(client, f"{API}/auth/owner/login/totp", json={"challenge_token": body["challenge_token"], "code": code})
    assert good.status_code == 200, good.text
    assert client.cookies.get("rg_owner_session")
    assert client.cookies.get("rg_owner_csrf")
    session = client.get(f"{API}/auth/owner/session", headers={"Origin": OWNER_ORIGIN})
    assert session.status_code == 200
    assert session.json()["user"]["role"] == "SUPER_ADMIN"

    # Challenge is single-use.
    replay = opost(client, f"{API}/auth/owner/login/totp", json={"challenge_token": body["challenge_token"], "code": code})
    assert_error(replay, 401, "CHALLENGE_EXPIRED")


def test_auth14b_owner_enrollment_returns_secret_once(client: TestClient, db) -> None:
    owner, secret = make_owner(db, enrolled=False)
    first = opost(client, f"{API}/auth/owner/login", json={"email": owner.email, "password": "OwnerPass!2026"})
    assert first.status_code == 200
    enrollment = first.json()["totp_enrollment"]
    assert enrollment is not None
    assert enrollment["secret"] == secret
    assert enrollment["otpauth_uri"].startswith("otpauth://totp/")

    code = pyotp.TOTP(secret).now()
    done = opost(client, f"{API}/auth/owner/login/totp", json={"challenge_token": first.json()["challenge_token"], "code": code})
    assert done.status_code == 200
    db.expire_all()
    assert owner.totp_enrolled_at is not None


def test_auth15_totp_replay_of_same_or_earlier_step_rejected(client: TestClient, db) -> None:
    owner, secret = make_owner(db)
    owner_login(client, owner, secret)

    step = int(datetime.now(UTC).timestamp()) // 30
    same_code = pyotp.TOTP(secret).at(step * 30)
    replay = opost(client, f"{API}/auth/owner/reauth", json={"password": "OwnerPass!2026", "code": same_code})
    assert_error(replay, 401, "INVALID_TOTP")

    earlier_code = pyotp.TOTP(secret).at((step - 1) * 30)
    earlier = opost(client, f"{API}/auth/owner/reauth", json={"password": "OwnerPass!2026", "code": earlier_code})
    assert_error(earlier, 401, "INVALID_TOTP")

    with time_machine.travel(datetime.now(UTC) + timedelta(seconds=31), tick=False):
        next_code = pyotp.TOTP(secret).now()
        accepted = opost(client, f"{API}/auth/owner/reauth", json={"password": "OwnerPass!2026", "code": next_code})
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["reauth_valid"] is True


def test_auth16_reauth_required_for_sensitive_owner_action(client: TestClient, db) -> None:
    owner, secret = make_owner(db)
    owner_login(client, owner, secret)

    member1 = make_member(db)
    make_membership(db, member1)
    member2 = make_member(db)
    make_membership(db, member2)

    path1 = f"{API}/owner/members/{member1.id}/membership/cancel"
    no_reauth = opost(client, path1, json={"reason": "Member requested cancellation"})
    assert_error(no_reauth, 403, "REAUTH_REQUIRED")

    reauthed = owner_reauth(client, owner, secret)
    assert reauthed.status_code == 200, reauthed.text
    session = client.get(f"{API}/auth/owner/session", headers={"Origin": OWNER_ORIGIN})
    assert session.json()["reauth_valid"] is True
    assert session.json()["reauthenticated_at"] is not None

    ok = opost(client, path1, json={"reason": "Member requested cancellation"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "CANCELLED"

    # Stale re-auth (> 10 minutes) is rejected again.
    db.execute(update(type(owner)).where(type(owner).id == owner.id).values(reauthenticated_at=datetime.now(UTC) - timedelta(minutes=11)))
    db.commit()
    stale = opost(client, f"{API}/owner/members/{member2.id}/membership/cancel", json={"reason": "Stale reauth check"})
    assert_error(stale, 403, "REAUTH_REQUIRED")


def test_auth17_rate_limit_fails_closed_when_redis_unavailable(client: TestClient, db, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import ratelimit
    from rg_db.models import OtpChallenge

    def broken():
        raise redis.ConnectionError("redis down")

    monkeypatch.setattr(ratelimit, "_client", broken)
    r = member_otp_request(client, new_phone(), "Redis Down")
    assert_error(r, 503, "RATE_LIMITER_UNAVAILABLE")
    assert count(db, OtpChallenge) == 0
