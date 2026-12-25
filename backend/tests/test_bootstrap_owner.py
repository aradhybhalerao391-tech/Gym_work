"""Integration tests for safe, repeatable local owner bootstrapping."""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path

import pytest
from app.config import Settings
from app.db import get_session_factory
from app.security import hash_password, verify_password
from fastapi.testclient import TestClient
from rg_db.models import AuditLog, OwnerLoginChallenge, User
from rg_db.models import Session as AuthSession
from sqlalchemy import select

scripts_path = str(Path(__file__).resolve().parents[2] / "scripts")
if scripts_path not in sys.path:
    sys.path.insert(0, scripts_path)
bootstrap_owner_script = import_module("bootstrap_owner")
dev_totp_reset_script = import_module("reset_dev_owner_totp")

pytestmark = pytest.mark.integration


def _phone() -> str:
    return f"+919{uuid.uuid4().int % 1_000_000_000:09d}"


def test_bootstrap_reuses_existing_owner_by_phone_and_preserves_totp(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = get_session_factory()()
    user_id = None
    phone = _phone()
    old_email = f"old-{uuid.uuid4().hex}@example.test"
    settings = Settings(
        app_env="test",
        bootstrap_owner_name="Bootstrap Owner",
        bootstrap_owner_email=f"new-{uuid.uuid4().hex}@example.test",
        bootstrap_owner_phone=phone,
        bootstrap_owner_password="Local-test-password-1",
    )
    monkeypatch.setattr(bootstrap_owner_script, "get_settings", lambda: settings)
    enrolled_at = datetime.now(UTC)
    totp_secret_enc = "preserve-encrypted-totp"

    try:
        existing = User(
            full_name="Existing Owner",
            email=old_email,
            phone=phone,
            role="SUPER_ADMIN",
            status="ACTIVE",
            password_hash=hash_password("Old-local-password-1"),
            totp_secret_enc=totp_secret_enc,
            totp_enrolled_at=enrolled_at,
        )
        db.add(existing)
        db.commit()
        user_id = existing.id

        bootstrapped = bootstrap_owner_script.bootstrap_owner(db)
        db.commit()

        assert bootstrapped.id == user_id
        assert bootstrapped.email == old_email
        assert bootstrapped.totp_secret_enc == totp_secret_enc
        assert bootstrapped.totp_enrolled_at == enrolled_at
        assert verify_password(bootstrapped.password_hash, settings.bootstrap_owner_password)
    finally:
        if user_id is not None:
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()


def test_bootstrap_refuses_to_promote_non_owner_matched_by_phone(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = get_session_factory()()
    user_id = None
    phone = _phone()
    member_email = f"member-{uuid.uuid4().hex}@example.test"
    settings = Settings(
        app_env="test",
        bootstrap_owner_name="Bootstrap Owner",
        bootstrap_owner_email=f"new-{uuid.uuid4().hex}@example.test",
        bootstrap_owner_phone=phone,
        bootstrap_owner_password="Local-test-password-1",
    )
    monkeypatch.setattr(bootstrap_owner_script, "get_settings", lambda: settings)

    try:
        member = User(
            full_name="Existing Member",
            email=member_email,
            phone=phone,
            role="MEMBER",
            status="ACTIVE",
        )
        db.add(member)
        db.commit()
        user_id = member.id

        with pytest.raises(SystemExit, match="already belongs to a non-owner account"):
            bootstrap_owner_script.bootstrap_owner(db)

        db.refresh(member)
        assert member.role == "MEMBER"
        assert member.email == member_email
    finally:
        if user_id is not None:
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()


def test_bootstrap_sets_configured_email_when_existing_owner_has_none(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = get_session_factory()()
    user_id = None
    phone = _phone()
    settings = Settings(
        app_env="test",
        bootstrap_owner_name="Bootstrap Owner",
        bootstrap_owner_email=f"new-{uuid.uuid4().hex}@example.test",
        bootstrap_owner_phone=phone,
        bootstrap_owner_password="Local-test-password-1",
    )
    monkeypatch.setattr(bootstrap_owner_script, "get_settings", lambda: settings)

    try:
        owner = User(
            full_name="Existing Owner",
            phone=phone,
            role="SUPER_ADMIN",
            status="ACTIVE",
            password_hash=hash_password("Old-local-password-1"),
        )
        db.add(owner)
        db.commit()
        user_id = owner.id

        bootstrapped = bootstrap_owner_script.bootstrap_owner(db)
        db.commit()

        assert bootstrapped.id == user_id
        assert bootstrapped.email == settings.bootstrap_owner_email
    finally:
        if user_id is not None:
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()


def test_dev_totp_reset_revokes_owner_access_and_writes_audit(
    client: TestClient,
) -> None:
    db = get_session_factory()()
    user_id = None
    now = datetime.now(UTC)

    try:
        owner = User(
            full_name="Recovery Owner",
            email=f"recovery-{uuid.uuid4().hex}@example.test",
            phone=_phone(),
            role="SUPER_ADMIN",
            status="ACTIVE",
            password_hash=hash_password("Local-test-password-1"),
            totp_secret_enc="encrypted-totp",
            totp_enrolled_at=now,
            reauthenticated_at=now,
        )
        db.add(owner)
        db.flush()
        user_id = owner.id
        auth_session = AuthSession(
            user_id=owner.id,
            audience="OWNER",
            token_hash=uuid.uuid4().hex,
            csrf_hash=uuid.uuid4().hex,
            expires_at=now,
            absolute_expires_at=now,
        )
        challenge = OwnerLoginChallenge(
            user_id=owner.id,
            token_hash=uuid.uuid4().hex,
            expires_at=now,
        )
        db.add_all((auth_session, challenge))
        db.commit()

        revoked, invalidated = dev_totp_reset_script.reset_owner_totp(db, owner)
        db.commit()

        assert revoked == 1
        assert invalidated == 1
        assert owner.totp_secret_enc is None
        assert owner.totp_enrolled_at is None
        assert owner.reauthenticated_at is None
        assert auth_session.revoked_at is not None
        assert challenge.consumed_at is not None
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "owner.totp_reset_dev",
                AuditLog.entity_id == str(owner.id),
            )
        )
        assert audit is not None
        assert audit.before == {"totp_enrolled": True}
        assert audit.after == {
            "totp_enrolled": False,
            "owner_sessions_revoked": 1,
            "pending_challenges_invalidated": 1,
        }
    finally:
        if user_id is not None:
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()


def test_unenrolled_owner_password_login_issues_new_totp_enrollment(
    client: TestClient,
) -> None:
    db = get_session_factory()()
    user_id = None
    email = f"owner-{uuid.uuid4().hex}@example.test"
    password = "Local-test-password-1"
    try:
        owner = User(
            full_name="New Enrollment Owner",
            email=email,
            phone=_phone(),
            role="SUPER_ADMIN",
            status="ACTIVE",
            password_hash=hash_password(password),
        )
        db.add(owner)
        db.commit()
        user_id = owner.id

        response = client.post(
            "/api/v1/auth/owner/login",
            json={"email": email, "password": password},
            headers={"Origin": "http://localhost:3001"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["mfa_required"] is True
        assert body["totp_enrollment"]["secret"]
        assert body["totp_enrollment"]["otpauth_uri"].startswith("otpauth://totp/")
        assert client.cookies.get("rg_owner_session") is None
    finally:
        if user_id is not None:
            db.query(User).filter(User.id == user_id).delete()
            db.commit()
        db.close()
