"""Unit tests for security helpers, phone normalization, hashing, TOTP, and Fernet."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import pyotp
import pytest
from app.config import Settings
from app.providers import send_sms_otp
from app.security import (
    constant_time_equals,
    decrypt_value,
    derive_dev_fernet_key,
    encrypt_value,
    generate_fernet_key,
    hash_password,
    hash_secret,
    mask_email,
    mask_phone,
    new_otp_code,
    new_qr_token,
    new_short_code,
    normalize_phone,
    sha256_hex,
    validate_email,
    verify_password,
    verify_secret,
    verify_totp_step,
)


def test_phone_normalization_accepts_valid_formats() -> None:
    assert normalize_phone("9876543210") == "+919876543210"
    assert normalize_phone("09876543210") == "+919876543210"
    assert normalize_phone("+91 98765 43210") == "+919876543210"
    assert normalize_phone("91-98765-43210") == "+919876543210"
    assert normalize_phone("00919876543210") == "+919876543210"


@pytest.mark.parametrize("bad", ["", "12345", "5123456789", "+14155551234", "98765432101", "abcdefghij"])
def test_phone_normalization_rejects_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_phone(bad)


def test_argon2_password_and_otp_secret_verification() -> None:
    pw_hash = hash_password("StrongPass!2026")
    assert verify_password(pw_hash, "StrongPass!2026") is True
    assert verify_password(pw_hash, "wrong") is False
    assert verify_password(None, "anything") is False

    otp = new_otp_code()
    assert len(otp) == 6 and otp.isdigit()
    otp_hash = hash_secret(otp, pepper="test-pepper")
    assert verify_secret(otp_hash, otp, pepper="test-pepper") is True
    assert verify_secret(otp_hash, otp, pepper="wrong-pepper") is False
    assert verify_secret(otp_hash, "000000", pepper="test-pepper") is False


def test_totp_verification_and_replay_rejection() -> None:
    secret = pyotp.random_base32()
    now = datetime(2026, 12, 21, 10, 0, 15, tzinfo=UTC)
    code = pyotp.TOTP(secret).at(now)
    step = verify_totp_step(secret, code, now=now, last_step=None)
    assert step is not None
    # Replaying the same step must be rejected.
    assert verify_totp_step(secret, code, now=now, last_step=step) is None
    # Earlier step must be rejected.
    assert verify_totp_step(secret, code, now=now, last_step=step + 1) is None
    # Invalid 6-digit code fails.
    assert verify_totp_step(secret, "abcdef", now=now, last_step=None) is None


def test_fernet_encryption_roundtrip_and_tamper() -> None:
    key = generate_fernet_key()
    cipher = encrypt_value("JBSWY3DPEHPK3PXP", key)
    assert decrypt_value(cipher, key) == "JBSWY3DPEHPK3PXP"
    other_key = derive_dev_fernet_key("different-seed")
    with pytest.raises(RuntimeError):
        decrypt_value(cipher, other_key)


def test_tokens_masking_and_email() -> None:
    raw, short = new_qr_token()
    assert len(raw) >= 32
    assert len(short) == 8
    assert len(new_short_code(8)) == 8
    assert sha256_hex("abc") == sha256_hex("abc")
    assert constant_time_equals("abc", "abc") is True
    assert constant_time_equals("abc", "abd") is False
    assert mask_phone("+919876543210").endswith("3210")
    assert mask_email("owner@royalgym.local").startswith("ow")
    assert validate_email("  Owner@RoyalGym.LOCAL ") == "owner@royalgym.local"
    with pytest.raises(ValueError):
        validate_email("not-an-email")


def test_dev_otp_is_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    phone = "+919876543210"
    settings = Settings(app_env="development", sms_provider="dev")
    with caplog.at_level(logging.INFO, logger="royal_gym.providers"):
        send_sms_otp(settings, phone, "123456")
    assert "123456" not in caplog.text
    assert phone not in caplog.text
    assert not caplog.records
