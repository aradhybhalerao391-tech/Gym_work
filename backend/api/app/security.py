"""Security primitives for authentication, tokens, and private data."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime
from urllib.parse import quote

from argon2 import PasswordHasher, exceptions
from argon2.low_level import Type
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, Field

_PASSWORD_HASHER = PasswordHasher(time_cost=2, memory_cost=64, parallelism=2, hash_len=32, type=Type.ID)
_PHONE_PATTERN = re.compile(r"^[6-9]\d{9}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_PATTERN = re.compile(r"^[a-z0-9._-]{3,64}$")
_SHORT_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    return _PASSWORD_HASHER.hash(password)


def verify_password(hashed: str | None, plain: str) -> bool:
    if not hashed:
        return False
    try:
        return _PASSWORD_HASHER.verify(hashed, plain)
    except (exceptions.VerificationError, exceptions.InvalidHashError):
        return False


def password_needs_rehash(hashed: str | None) -> bool:
    if not hashed:
        return False
    try:
        return _PASSWORD_HASHER.check_needs_rehash(hashed)
    except exceptions.InvalidHashError:
        return False


def hash_secret(value: str, *, pepper: str = "") -> str:
    return _PASSWORD_HASHER.hash(pepper + value)


def verify_secret(hashed: str | None, value: str, *, pepper: str = "") -> bool:
    if not hashed:
        return False
    if hashed.startswith("$argon2"):
        try:
            return _PASSWORD_HASHER.verify(hashed, pepper + value)
        except (exceptions.VerificationError, exceptions.InvalidHashError):
            return False
    digest = hashlib.sha256((pepper + value).encode()).hexdigest()
    return hmac.compare_digest(digest, hashed)


def new_otp_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def normalize_phone(phone: str) -> str:
    raw = phone.strip()
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0091") and len(digits) == 14:
        national = digits[4:]
    elif digits.startswith("91") and len(digits) == 12:
        national = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        national = digits[1:]
    elif len(digits) == 10:
        national = digits
    else:
        raise ValueError("Enter a valid 10-digit Indian mobile number.")
    if not _PHONE_PATTERN.fullmatch(national):
        raise ValueError("Enter a valid 10-digit Indian mobile number.")
    return f"+91{national}"


def validate_email(email: str) -> str:
    normalized = email.strip().lower()
    if not _EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Enter a valid email address.")
    return normalized


def normalize_username(username: str) -> str:
    normalized = username.strip().lower()
    if not _USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError("Username must be 3–64 characters using lowercase letters, numbers, dots, underscores or hyphens.")
    return normalized


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_provisioning_uri(secret: str, email: str, issuer: str = "ROYAL GYM") -> str:
    label = quote(f"{issuer}:{email}")
    return f"otpauth://totp/{label}?secret={quote(secret)}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def verify_totp_step(
    secret: str,
    code: str,
    *,
    now: datetime,
    last_step: int | None = None,
    valid_window: int = 1,
) -> int | None:
    if not re.fullmatch(r"\d{6}", code) or valid_window < 0:
        return None
    try:
        encoded = secret.strip().upper().rstrip("=")
        encoded += "=" * ((8 - len(encoded) % 8) % 8)
        key = base64.b32decode(encoded, casefold=True)
    except (ValueError, base64.binascii.Error):
        return None

    current_step = int(now.timestamp()) // 30
    for step in range(current_step - valid_window, current_step + valid_window + 1):
        if step < 0 or (last_step is not None and step <= last_step):
            continue
        digest = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        value = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
        if hmac.compare_digest(f"{value % 1_000_000:06d}", code):
            return step
    return None


def validate_new_member_password(
    new_password: str,
    current_password: str,
    *,
    username: str | None = None,
    full_name: str | None = None,
) -> tuple[bool, str | None]:
    if not 12 <= len(new_password) <= 128:
        return False, "Password must be between 12 and 128 characters."
    if new_password == current_password:
        return False, "Choose a password different from your temporary password."
    if not any(char.isupper() for char in new_password):
        return False, "Password must include an uppercase letter."
    if not any(char.islower() for char in new_password):
        return False, "Password must include a lowercase letter."
    if not any(char.isdigit() for char in new_password):
        return False, "Password must include a number."
    if not any(not char.isalnum() for char in new_password):
        return False, "Password must include a symbol."

    lowered = new_password.casefold()
    if username and username.casefold() in lowered:
        return False, "Password must not contain your username."
    if full_name:
        name_tokens = [part.casefold() for part in full_name.split() if len(part) >= 3]
        if any(token in lowered for token in name_tokens):
            return False, "Password must not contain your name."
    return True, None


def generate_fernet_key() -> str:
    return Fernet.generate_key().decode("ascii")


def derive_dev_fernet_key(seed: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest()).decode("ascii")


def encrypt_value(value: str, key: str) -> str:
    try:
        return Fernet(key.encode("ascii")).encrypt(value.encode()).decode("ascii")
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Encryption key is invalid.") from exc


def decrypt_value(value: str, key: str) -> str:
    try:
        return Fernet(key.encode("ascii")).decrypt(value.encode()).decode()
    except (InvalidToken, ValueError, TypeError, UnicodeDecodeError) as exc:
        raise RuntimeError("Encrypted value could not be decrypted.") from exc


def sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def hmac_sha256_hex(key: str, value: str) -> str:
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def new_token(length: int = 32) -> str:
    if length < 16:
        raise ValueError("Token length must be at least 16 bytes.")
    return secrets.token_urlsafe(length)


def new_csrf_token() -> str:
    return new_token()


def new_qr_token() -> tuple[str, str]:
    return secrets.token_hex(32), new_short_code()


def new_short_code(length: int = 8) -> str:
    if length < 4:
        raise ValueError("Short code length must be at least 4 characters.")
    return "".join(secrets.choice(_SHORT_CODE_ALPHABET) for _ in range(length))


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left, right)


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return f"****{digits[-4:]}" if len(digits) >= 4 else "****"


def mask_email(email: str) -> str:
    local, separator, domain = email.partition("@")
    if not separator:
        return "***"
    return f"{local[:2]}***@{domain}"


class TemporaryPassword(BaseModel):
    password: str = Field(min_length=12, max_length=128)
    expires_at: datetime | None = Field(default=None)


def new_temporary_password(length: int = 16) -> str:
    if length < 12:
        raise ValueError("Temporary password length must be at least 12.")
    pools = ("ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnopqrstuvwxyz", "23456789", "!@#$%^&*()-_=+[]{}|;:,.<>?/`~")
    chars = [secrets.choice(pool) for pool in pools]
    alphabet = "".join(pools)
    chars.extend(secrets.choice(alphabet) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)
