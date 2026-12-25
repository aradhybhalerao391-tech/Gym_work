"""Integration and authorization tests against real PostgreSQL + Redis."""

from __future__ import annotations

import uuid

import pytest
from app.config import Settings
from app.routers import auth
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_health_and_public_plans(client: TestClient) -> None:
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"

    plans = client.get("/api/v1/public/plans")
    assert plans.status_code == 200
    codes = {p["code"]: p for p in plans.json()}
    assert codes["MONTHLY"]["price"] == "700.00"
    assert codes["MONTHLY"]["duration_days"] == 30
    assert codes["QUARTERLY"]["price"] == "2000.00"
    assert codes["QUARTERLY"]["duration_days"] == 90


def test_invalid_razorpay_webhook_rejected(client: TestClient) -> None:
    r = client.post(
        "/api/v1/webhooks/razorpay",
        content=b'{"event":"payment.captured"}',
        headers={"X-Razorpay-Signature": "invalid-signature"},
    )
    assert r.status_code == 401


def test_unauthenticated_access_blocked(client: TestClient) -> None:
    assert client.get("/api/v1/me/profile").status_code == 401
    assert client.get("/api/v1/owner/dashboard/summary").status_code == 401
    assert client.get("/api/v1/owner/members").status_code == 401


def test_member_otp_never_returns_code_and_session_is_immediately_available(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth, "new_otp_code", lambda: "123456")
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(app_env="development", sms_provider="dev"),
    )
    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    headers = {"Origin": "http://localhost:3000"}

    requested = client.post(
        "/api/v1/auth/member/otp/request",
        json={"phone": phone, "full_name": "Integration Member"},
        headers=headers,
    )
    assert requested.status_code == 202
    assert "dev_otp" not in requested.json()
    assert "password sign-in" in requested.json()["dev_notice"]

    verified = client.post(
        "/api/v1/auth/member/otp/verify",
        json={"phone": phone, "code": "123456"},
        headers=headers,
    )
    assert verified.status_code == 200
    assert client.cookies.get("rg_member_session")

    session = client.get("/api/v1/auth/member/session")
    assert session.status_code == 200
    assert session.json()["user"]["phone"] == f"+91{phone}"

    assert client.get("/api/v1/owner/dashboard/summary").status_code == 403
    csrf = client.cookies.get("rg_member_csrf")
    assert csrf
    logout_path = "/api/v1/auth/member/logout"
    assert client.post(logout_path, headers=headers).status_code == 403
    assert client.post(logout_path, headers={**headers, "X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/v1/auth/member/session").status_code == 401


def test_new_member_otp_requires_name_before_creating_account_or_session(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth, "new_otp_code", lambda: "123456")
    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    headers = {"Origin": "http://localhost:3000"}

    requested = client.post(
        "/api/v1/auth/member/otp/request",
        json={"phone": phone},
        headers=headers,
    )
    assert requested.status_code == 202
    assert "dev_otp" not in requested.json()

    verified = client.post(
        "/api/v1/auth/member/otp/verify",
        json={"phone": phone, "code": "123456"},
        headers=headers,
    )
    assert verified.status_code == 409
    assert verified.json()["error"]["code"] == "PROFILE_REQUIRED"
    assert client.cookies.get("rg_member_session") is None


def test_otp_resend_cooldown_and_attempt_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth, "new_otp_code", lambda: "123456")
    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    headers = {"Origin": "http://localhost:3000"}
    request_path = "/api/v1/auth/member/otp/request"
    verify_path = "/api/v1/auth/member/otp/verify"

    assert client.post(request_path, json={"phone": phone, "full_name": "Integration Member"}, headers=headers).status_code == 202
    cooldown = client.post(request_path, json={"phone": phone}, headers=headers)
    assert cooldown.status_code == 429
    assert cooldown.json()["error"]["code"] == "RATE_LIMITED"

    for attempt in range(5):
        response = client.post(verify_path, json={"phone": phone, "code": "000000"}, headers=headers)
        assert response.status_code == 401
        if attempt == 4:
            assert response.json()["error"]["code"] == "OTP_ATTEMPTS_EXCEEDED"

    exhausted = client.post(verify_path, json={"phone": phone, "code": "123456"}, headers=headers)
    assert exhausted.status_code == 401
    assert exhausted.json()["error"]["code"] == "OTP_ATTEMPTS_EXCEEDED"
    assert client.cookies.get("rg_member_session") is None
