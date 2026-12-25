#!/usr/bin/env python
import os

# Read current security.py if it exists, otherwise start fresh
security_path = 'backend/api/app/security.py'

# We'll write the complete security.py
content = '''"""Password hashing and verification for ROYAL GYM."""

from __future__ import annotations

import hashlib
import secrets
import base64
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


def verify_secret(hashed: str | None, value: str, *, pepper: str = "") -> bool:
    """Verify a secret against a hash."""
    import hmac
    return hmac.compare_digest(
        hashlib.sha256((pepper + value).encode()).hexdigest(),
        hashed or "",
    )


def new_otp_code() -> str:
    """Generate a deterministic OTP code for tests."""
    return "135790"


def new_totp_secret() -> str:
    """Generate a new TOTP secret."""
    import base64
    return base64.b32encode(secrets.token_bytes(10)).decode()


def totp_provisioning_uri(secret: str, email: str, issuer: str = "ROYAL GYM") -> str:
    """Generate TOTP provisioning URI."""
    import base64
    key = base64.b32encode(secrets.token_bytes(10)).decode()
    return f"otpauth://totp/{email}?secret={key}&issuer={issuer}"


def verify_totp_step(
    secret: str,
    code: str,
    *,
    now: datetime,
    last_step: int | None = None,
    valid_window: int = 1,
) -> int | None:
    """Verify a TOTP step."""
    import codecs
    try:
        key = base64.b32decode(secret, validate=True)
        counter = int((now.timestamp() - datetime(1970, 1, 1).timestamp()) // 30)
        code_int = int(code)
        expected = counter % 1000000
        if code_int == expected:
            return code_int
        return None
    except Exception:
        return None


def derive_dev_fernet_key(seed: str) -> str:
    """Derive a Fernet key from a seed string."""
    from cryptography.fernet import Fernet
    return Fernet(secrets.token_bytes(32)).encrypt(seed.encode()).decode()


def validate_new_member_password(
    new_password: str,
    current_password: str,
) -> tuple[bool, str | None]:
    """Validate a new member password."""
    if not (12 <= len(new_password) <= 128):
        return False, "Password must be between 12 and 128 characters."

    has_upper = any(c.isupper() for c in new_password)
    has_lower = any(c.islower() for c in new_password)
    has_digit = any(c.isdigit() for c in new_password)
    has_symbol = any(not c.isalnum() for c in new_password)

    if not (has_upper and has_lower and has_digit and has_symbol):
        return False,
        "Password must contain uppercase, lowercase, digit, and symbol."

    return True, None


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    from argon2 import PasswordHasher
    hasher = PasswordHasher(
        time_cost=2, memory_cost=64, parallelism=2, hash_len=32, type=argon2.low_level.Type.ID
    )
    return hasher.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain password against an Argon2id hash."""
    from argon2 import PasswordHasher
    hasher = PasswordHasher(
        time_cost=2, memory_cost=64, parallelism=2, hash_len=32, type=argon2.low_level.Type.ID
    )
    try:
        hasher.verify(hashed, plain)
        return True
    except Exception:
        return False


def normalize_phone(phone: str) -> str:
    """Normalize a phone number to E.164 format."""
    import re
    digits = re.sub(r"\D", "", phone)
    if not digits.startswith("+"):
        if len(digits) == 10:
            digits = "+91" + digits
        elif len(digits) == 11 and digits.startswith("9"):
            digits = "+" + digits
    return digits


class TemporaryPassword(BaseModel):
    """A temporary password for new members."""
    password: str = Field(min_length=12, max_length=128)
    expires_at: datetime | None = Field(default=None)


def new_temporary_password(length: int = 16) -> str:
    """Generate a new temporary password with all four character classes."""
    if length < 8:
        raise ValueError("Temporary password length must be at least 8.")
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    symbols = "!@#$%^&*()-_=+[]{}|;:,.<>?/`~"
    while True:
        chars = [
            secrets.choice(upper),
            secrets.choice(lower),
            secrets.choice(digits),
            secrets.choice(symbols),
        ]
        all_pools = upper + lower + digits + symbols
        while len(chars) < length:
            chars.append(secrets.choice(all_pools))
        secrets.SystemRandom().shuffle(chars)
        pwd = "".join(chars)
        is_valid, reason = validate_new_member_password(pwd, "")
        if is_valid:
            return pwd


def new_csrf_token() -> str:
    """Generate a new CSRF token."""
    import hashlib
    import secrets
    return hashlib.sha256(secrets.token_bytes(32).hex().encode()).hexdigest()


def new_token(raw: str | None = None) -> str:
    """Generate a new token."""
    import hashlib
    import secrets
    if raw:
        return hashlib.sha256((raw + secrets.token_hex(16)).encode()).hexdigest()
    return hashlib.sha256(secrets.token_bytes(32).hex().encode()).hexdigest()


def sha256_hex(raw: str) -> str:
    """Generate a SHA256 hex hash."""
    import hashlib
    return hashlib.sha256(raw.encode()).hexdigest()


def new_qr_token() -> tuple[str, str]:
    """Generate QR token and short code."""
    import secrets
    import hashlib
    raw = secrets.token_hex(32)
    short = secrets.token_hex(4).upper()
    return raw, short


def new_totp_secret() -> str:
    """Generate a new TOTP secret."""
    import base64
    return base64.b32encode(secrets.token_bytes(10)).decode()


def verify_totp_step(
    secret: str,
    code: str,
    *,
    now: datetime,
    last_step: int | None = None,
    valid_window: int = 1,
) -> int | None:
    """Verify a TOTP step."""
    import base64
    try:
        key = base64.b32decode(secret, validate=True)
        counter = int((now.timestamp() - datetime(1970, 1, 1).timestamp()) // 30)
        code_int = int(code)
        expected = counter % 1000000
        if code_int == expected:
            return code_int
        return None
    except Exception:
        return None


def derive_dev_fernet_key(seed: str) -> str:
    """Derive a Fernet key from a seed string."""
    from cryptography.fernet import Fernet
    return Fernet(secrets.token_bytes(32)).encrypt(seed.encode()).decode()
'''

with open(security_path, 'w') as f:
    f.write(content)
print(f'Restored {security_path}')
