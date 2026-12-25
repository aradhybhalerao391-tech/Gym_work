"""Integration tests for member credential auth: owner provisioning, mandatory password change, reset and session revocation."""

from __future__ import annotations

import pytest
import redis
from fastapi.testclient import TestClient
from helpers import (
    API,
    FIXED_OTP,
    MEMBER_ORIGIN,
    OWNER_PASSWORD,
    assert_error,
    audit_actions,
    count,
    make_owner,
    member_login,
    member_otp_request,
    mget,
    mpost,
    oget,
    opost,
    owner_login,
)
from sqlalchemy import select

pytestmark = pytest.mark.integration


def _owner_client(client_factory, db, *, role: str = "SUPER_ADMIN"):
    owner, secret = make_owner(db, role=role)
    oc = client_factory()
    owner_login(oc, owner, secret)
    return oc, owner, secret


def _password_login(client: TestClient, identifier: str, password: str):
    return client.post(
        f"{API}/auth/member/login",
        json={"identifier": identifier, "password": password},
        headers={"Origin": MEMBER_ORIGIN},
    )


def _create_member(oc: TestClient, *, full_name: str, phone: str, email: str | None = None, username: str | None = None):
    payload: dict[str, str] = {"full_name": full_name, "phone": phone}
    if email is not None:
        payload["email"] = email
    if username is not None:
        payload["username"] = username
    return opost(oc, f"{API}/owner/members", json=payload)


def test_member_credentials01_owner_creates_members_with_resolved_usernames(client: TestClient, client_factory, db) -> None:
    from rg_db.models import AuditLog, MemberProfile, User

    oc, _owner, _ = _owner_client(client_factory, db)

    # Email-derived username.
    created = _create_member(oc, full_name="New Member", phone="9876500001", email="New.Member@Example.com")
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["member"]["username"] == "new.member"
    assert body["member"]["phone"] == "+919876500001"
    assert body["member"]["email"] == "new.member@example.com"
    assert body["member"]["must_change_password"] is True
    assert body["credentials"]["username"] == "new.member"
    temp = body["credentials"]["temporary_password"]
    assert len(temp) == 16
    assert any(c.isupper() for c in temp) and any(c.islower() for c in temp) and any(c.isdigit() for c in temp)
    assert any(not c.isalnum() for c in temp)

    member_user = db.get(User, body["member"]["id"])
    assert member_user is not None
    assert member_user.username == "new.member"
    assert member_user.must_change_password is True
    assert member_user.password_changed_at is None
    assert member_user.password_hash and member_user.password_hash.startswith("$argon2id$")
    assert temp not in member_user.password_hash
    profile = db.get(MemberProfile, member_user.id)
    assert profile is not None and profile.email == "new.member@example.com"

    # Explicit username is lowercased and validated.
    explicit = _create_member(oc, full_name="Rahul Example", phone="9876500002", username="Rahul_01")
    assert explicit.status_code == 201, explicit.text
    assert explicit.json()["member"]["username"] == "rahul_01"
    assert explicit.json()["credentials"]["username"] == "rahul_01"

    # Slug from full name, unique suffix on collision.
    derived = _create_member(oc, full_name="Asha Verma", phone="9876500003")
    assert derived.status_code == 201, derived.text
    assert derived.json()["member"]["username"] == "asha-verma"
    derived2 = _create_member(oc, full_name="Asha Verma", phone="9876500004")
    assert derived2.status_code == 201, derived2.text
    assert derived2.json()["member"]["username"] == "asha-verma-2"

    # Email handle collision across domains gets a unique suffix.
    handle_dup = _create_member(oc, full_name="Other Domain", phone="9876500013", email="new.member@other.example")
    assert handle_dup.status_code == 201, handle_dup.text
    assert handle_dup.json()["member"]["username"] == "new.member-2"

    # Conflicts.
    assert_error(_create_member(oc, full_name="Phone Dup", phone="9876500001"), 409, "PHONE_TAKEN")
    assert_error(_create_member(oc, full_name="Email Dup", phone="9876500005", email="NEW.MEMBER@example.com"), 409, "EMAIL_TAKEN")
    assert_error(_create_member(oc, full_name="User Dup", phone="9876500006", username="rahul_01"), 409, "USERNAME_TAKEN")

    # Validation.
    assert_error(_create_member(oc, full_name="Bad Phone", phone="123456"), 422, "INVALID_PHONE")
    assert_error(_create_member(oc, full_name="Bad Email", phone="9876500007", email="not-an-email"), 422, "INVALID_EMAIL")
    assert_error(_create_member(oc, full_name="Bad User", phone="9876500008", username="Bad Name!"), 422, "INVALID_USERNAME")

    # Audit contains no plaintext temporary password.
    created_audits = audit_actions(db, "owner.member_created")
    assert len(created_audits) == 5
    assert any(a.after and a.after.get("username") == "new.member" for a in created_audits)
    for row in audit_actions(db):
        blob = f"{row.before} {row.after} {row.reason}"
        assert temp not in blob
        assert explicit.json()["credentials"]["temporary_password"] not in blob

    # An active OWNER (not only SUPER_ADMIN) can provision a member.
    owner_oc, _, _ = _owner_client(client_factory, db, role="OWNER")
    by_owner = _create_member(owner_oc, full_name="Owner Created", phone="9876500009")
    assert by_owner.status_code == 201, by_owner.text
    assert by_owner.json()["member"]["username"] == "owner-created"

    # Member sessions and unauthenticated clients cannot create members.
    member = member_login(client)
    denied = opost(client, f"{API}/owner/members", json={"full_name": "Forbidden", "phone": "9876500011"})
    assert_error(denied, 403, "FORBIDDEN")
    anon = client_factory()
    unauth = opost(anon, f"{API}/owner/members", json={"full_name": "Anon", "phone": "9876500012"})
    assert_error(unauth, 401, "UNAUTHENTICATED")
    assert member["role"] == "MEMBER"
    assert count(db, AuditLog, AuditLog.action == "owner.member_created") == 6


def test_member_credentials02_login_restricted_session_otp_block_and_change_password(client: TestClient, client_factory, db, settings) -> None:
    from rg_db.models import OtpChallenge, User
    from rg_db.models import Session as AuthSession

    oc, _, _ = _owner_client(client_factory, db)
    created = _create_member(oc, full_name="Credential Tester", phone="9876500010", email="session.user@example.com")
    assert created.status_code == 201, created.text
    member_id = created.json()["member"]["id"]
    username = created.json()["credentials"]["username"]
    temp_password = created.json()["credentials"]["temporary_password"]

    member_client = client_factory()

    # Generic failure for unknown identifier, wrong password and non-member roles.
    unknown = _password_login(member_client, "nobody@example.com", "Whatever!123")
    assert_error(unknown, 401, "INVALID_CREDENTIALS")
    wrong = _password_login(member_client, username, "WrongPassword!9")
    assert_error(wrong, 401, "INVALID_CREDENTIALS")
    owner_for_login, _ = make_owner(db)
    owner_on_member_login = _password_login(member_client, owner_for_login.email, OWNER_PASSWORD)
    assert_error(owner_on_member_login, 401, "INVALID_CREDENTIALS")
    failed_audits = audit_actions(db, "auth.member_login_failed")
    assert len(failed_audits) == 3
    for row in failed_audits:
        blob = f"{row.before} {row.after} {row.reason}"
        assert "WrongPassword!9" not in blob
        assert temp_password not in blob

    # Login by email (case-insensitive) with the temporary password.
    login_resp = _password_login(member_client, "SESSION.USER@Example.COM", temp_password)
    assert login_resp.status_code == 200, login_resp.text
    login_body = login_resp.json()
    assert login_body["must_change_password"] is True
    assert login_body["user"]["username"] == "session.user"
    assert login_body["user"]["must_change_password"] is True
    assert login_body["session_expires_at"]
    set_cookies = login_resp.headers.get_list("set-cookie")
    session_cookie = next(c for c in set_cookies if c.startswith("rg_member_session="))
    csrf_cookie = next(c for c in set_cookies if c.startswith("rg_member_csrf="))
    assert "HttpOnly" in session_cookie
    assert "SameSite=lax" in session_cookie or "samesite=lax" in session_cookie.lower()
    assert "HttpOnly" not in csrf_cookie
    assert "SameSite=lax" in csrf_cookie or "samesite=lax" in csrf_cookie.lower()

    # Restricted session is denied on normal member endpoints but allowed on session/logout/change-password.
    assert_error(mget(member_client, f"{API}/me/dashboard"), 403, "PASSWORD_CHANGE_REQUIRED")
    assert_error(mget(member_client, f"{API}/me/profile"), 403, "PASSWORD_CHANGE_REQUIRED")
    assert_error(mget(member_client, f"{API}/auth/member/sessions"), 403, "PASSWORD_CHANGE_REQUIRED")
    session_resp = mget(member_client, f"{API}/auth/member/session")
    assert session_resp.status_code == 200
    assert session_resp.json()["must_change_password"] is True
    assert session_resp.json()["user"]["must_change_password"] is True

    # Logout remains usable for a restricted session.
    logout = mpost(member_client, f"{API}/auth/member/logout")
    assert logout.status_code == 204
    assert member_client.cookies.get("rg_member_session") is None

    # Login by Indian phone without +91.
    phone_login = _password_login(member_client, "9876500010", temp_password)
    assert phone_login.status_code == 200, phone_login.text
    assert phone_login.json()["must_change_password"] is True

    # OTP verification is rejected without creating a session while the temporary password is active.
    otp_client = client_factory()
    assert member_otp_request(otp_client, "9876500010", "Credential Tester").status_code == 202
    otp_verify = otp_client.post(f"{API}/auth/member/otp/verify", json={"phone": "9876500010", "code": FIXED_OTP}, headers={"Origin": MEMBER_ORIGIN})
    assert_error(otp_verify, 403, "PASSWORD_CHANGE_REQUIRED")
    assert otp_client.cookies.get("rg_member_session") is None
    challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.phone == "+919876500010"))
    db.refresh(challenge)
    assert challenge.consumed_at is not None
    assert count(db, AuthSession, AuthSession.user_id == member_id, AuthSession.revoked_at.is_(None)) == 1

    # Password change validations.
    assert_error(
        mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": "Nope!12345", "new_password": "Vault#Gym2026Strong"}),
        400,
        "INVALID_CURRENT_PASSWORD",
    )
    assert_error(
        mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": temp_password, "new_password": "short"}),
        422,
        "WEAK_PASSWORD",
    )
    assert_error(
        mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": temp_password, "new_password": "alllowercase123!"}),
        422,
        "WEAK_PASSWORD",
    )
    assert_error(
        mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": temp_password, "new_password": "Vault#session.user2026"}),
        422,
        "WEAK_PASSWORD",
    )
    assert_error(
        mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": temp_password, "new_password": "Vault#Credential2026"}),
        422,
        "WEAK_PASSWORD",
    )
    assert_error(
        mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": temp_password, "new_password": temp_password}),
        422,
        "WEAK_PASSWORD",
    )

    # Second concurrent temporary session.
    second_client = client_factory()
    assert _password_login(second_client, username, temp_password).status_code == 200
    before_session = mget(member_client, f"{API}/auth/member/session").json()
    old_session_id = before_session["session_id"]
    old_raw_token = member_client.cookies.get("rg_member_session")
    assert old_raw_token

    new_password = "Vault#Gym2026Strong"
    changed = mpost(member_client, f"{API}/auth/member/change-password", json={"current_password": temp_password, "new_password": new_password})
    assert changed.status_code == 200, changed.text
    changed_body = changed.json()
    assert changed_body["must_change_password"] is False
    assert changed_body["user"]["must_change_password"] is False
    assert changed_body["user"]["username"] == username
    assert changed_body["session_expires_at"]
    assert member_client.cookies.get("rg_member_session") != old_raw_token

    db.expire_all()
    user = db.get(User, member_id)
    assert user is not None
    assert user.must_change_password is False
    assert user.password_changed_at is not None

    # All old sessions were revoked and the current session rotated.
    assert_error(mget(second_client, f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")
    replay = client_factory()
    replay.cookies.set("rg_member_session", old_raw_token)
    assert_error(replay.get(f"{API}/auth/member/session", headers={"Origin": MEMBER_ORIGIN}), 401, "UNAUTHENTICATED")
    new_session = mget(member_client, f"{API}/auth/member/session")
    assert new_session.status_code == 200
    assert new_session.json()["session_id"] != old_session_id
    assert new_session.json()["must_change_password"] is False
    assert mget(member_client, f"{API}/me/dashboard").status_code == 200

    # Old temporary password no longer works; new password does (username login).
    old_attempt = client_factory()
    assert_error(_password_login(old_attempt, username, temp_password), 401, "INVALID_CREDENTIALS")
    fresh_client = client_factory()
    new_login = _password_login(fresh_client, username, new_password)
    assert new_login.status_code == 200, new_login.text
    assert new_login.json()["must_change_password"] is False
    assert mget(fresh_client, f"{API}/me/dashboard").status_code == 200

    # OTP login for a member without the temporary-password flag still works.
    redis.Redis.from_url(settings.redis_url, protocol=2).delete("rg:cd:otp:+919876500010")
    otp_after = client_factory()
    assert member_otp_request(otp_after, "9876500010", "Credential Tester").status_code == 202
    verified = otp_after.post(f"{API}/auth/member/otp/verify", json={"phone": "9876500010", "code": FIXED_OTP}, headers={"Origin": MEMBER_ORIGIN})
    assert verified.status_code == 200, verified.text
    assert verified.json()["is_new_user"] is False
    assert verified.json()["user"]["must_change_password"] is False

    # Audit coverage and no plaintext passwords.
    actions = {a.action for a in audit_actions(db)}
    assert {"owner.member_created", "auth.member_login_failed", "auth.member_login", "auth.member_password_changed"} <= actions
    password_changed_audits = audit_actions(db, "auth.member_password_changed")
    assert len(password_changed_audits) == 1
    assert password_changed_audits[0].after["sessions_revoked"] >= 2
    assert password_changed_audits[0].after["must_change_password"] is False
    for row in audit_actions(db):
        blob = f"{row.before} {row.after} {row.reason}"
        assert temp_password not in blob
        assert new_password not in blob


def test_member_credentials03_owner_resets_credentials_revokes_sessions_and_audits(client: TestClient, client_factory, db) -> None:
    from rg_db.models import AuditLog, User

    oc, _, _ = _owner_client(client_factory, db)
    created = _create_member(oc, full_name="Reset Target", phone="9876500020", email="reset.target@example.com")
    assert created.status_code == 201, created.text
    member_id = created.json()["member"]["id"]
    first_username = created.json()["credentials"]["username"]
    temp1 = created.json()["credentials"]["temporary_password"]

    member_client = client_factory()
    second_client = client_factory()
    assert _password_login(member_client, first_username, temp1).status_code == 200
    assert _password_login(second_client, first_username, temp1).status_code == 200
    assert_error(mget(member_client, f"{API}/me/dashboard"), 403, "PASSWORD_CHANGE_REQUIRED")

    detail = oget(oc, f"{API}/owner/members/{member_id}")
    assert detail.status_code == 200, detail.text
    account = detail.json()["account"]
    assert account["username"] == first_username
    assert account["must_change_password"] is True
    assert account["has_password"] is True
    assert account["password_changed_at"] is None
    assert account["active_sessions"] == 2
    assert detail.json()["member"]["username"] == first_username
    assert detail.json()["member"]["must_change_password"] is True

    listed = oget(oc, f"{API}/owner/members?query=reset.target")
    assert listed.status_code == 200
    found = next(m for m in listed.json()["data"] if m["id"] == member_id)
    assert found["username"] == first_username
    assert found["must_change_password"] is True

    # Reset with an explicit username revokes every active member session.
    new_username = "reset.target.new"
    reset = opost(oc, f"{API}/owner/members/{member_id}/reset-credentials", json={"username": new_username})
    assert reset.status_code == 200, reset.text
    reset_body = reset.json()
    assert reset_body["must_change_password"] is True
    assert reset_body["credentials"]["username"] == new_username
    temp2 = reset_body["credentials"]["temporary_password"]
    assert temp2 != temp1
    assert_error(mget(member_client, f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")
    assert_error(mget(second_client, f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")
    detail2 = oget(oc, f"{API}/owner/members/{member_id}").json()
    assert detail2["account"]["active_sessions"] == 0
    assert detail2["account"]["username"] == new_username
    assert detail2["account"]["must_change_password"] is True
    assert detail2["account"]["password_changed_at"] is None

    old_login = client_factory()
    assert_error(_password_login(old_login, first_username, temp1), 401, "INVALID_CREDENTIALS")
    old_username_login = client_factory()
    assert_error(_password_login(old_username_login, new_username, temp1), 401, "INVALID_CREDENTIALS")
    new_login_client = client_factory()
    new_login = _password_login(new_login_client, new_username, temp2)
    assert new_login.status_code == 200, new_login.text
    assert new_login.json()["must_change_password"] is True
    assert_error(mget(new_login_client, f"{API}/me/dashboard"), 403, "PASSWORD_CHANGE_REQUIRED")
    assert oget(oc, f"{API}/owner/members/{member_id}").json()["account"]["active_sessions"] == 1

    # Reset without a body keeps the current username and revokes sessions again.
    reset2 = opost(oc, f"{API}/owner/members/{member_id}/reset-credentials")
    assert reset2.status_code == 200, reset2.text
    temp3 = reset2.json()["credentials"]["temporary_password"]
    assert reset2.json()["credentials"]["username"] == new_username
    assert temp3 not in {temp1, temp2}
    assert_error(mget(new_login_client, f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")

    # Active OWNER (not super admin) can revoke sessions; non-owners cannot call owner routes.
    owner_oc, _, _ = _owner_client(client_factory, db, role="OWNER")
    login_for_revoke = client_factory()
    assert _password_login(login_for_revoke, new_username, temp3).status_code == 200
    assert_error(
        opost(login_for_revoke, f"{API}/owner/members/{member_id}/reset-credentials", json={"username": "nope"}),
        403,
        "FORBIDDEN",
    )
    revoked = opost(owner_oc, f"{API}/owner/members/{member_id}/revoke-sessions")
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked"] == 1
    assert_error(mget(login_for_revoke, f"{API}/auth/member/session"), 401, "UNAUTHENTICATED")
    assert oget(owner_oc, f"{API}/owner/members/{member_id}").json()["account"]["active_sessions"] == 0

    # Revoking sets nothing else; password remains temporarily set and must be changed.
    db.expire_all()
    member = db.get(User, member_id)
    assert member is not None
    assert member.must_change_password is True
    assert member.password_changed_at is None
    assert oget(owner_oc, f"{API}/owner/members/{member_id}").json()["account"]["has_password"] is True

    # Audit trail for reset/revocation contains counts and usernames, never plaintext passwords.
    resets = audit_actions(db, "owner.member_credentials_reset")
    assert len(resets) == 2
    assert {r.after["username"] for r in resets} == {new_username}
    assert {r.after["sessions_revoked"] for r in resets} == {1, 2}
    revocations = audit_actions(db, "owner.member_sessions_revoked")
    assert len(revocations) == 1
    assert revocations[0].after["revoked"] == 1
    for row in audit_actions(db):
        blob = f"{row.before} {row.after} {row.reason}"
        for secret in (temp1, temp2, temp3):
            assert secret not in blob
    assert count(db, AuditLog, AuditLog.action == "owner.member_credentials_reset") == 2

    # Unknown member id returns 404.
    assert_error(opost(oc, f"{API}/owner/members/00000000-0000-0000-0000-000000000000/reset-credentials"), 404, "NOT_FOUND")
    assert_error(opost(oc, f"{API}/owner/members/00000000-0000-0000-0000-000000000000/revoke-sessions"), 404, "NOT_FOUND")
