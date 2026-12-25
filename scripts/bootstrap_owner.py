"""Create or update the initial SUPER_ADMIN owner from environment settings.

Usage: uv run python scripts/bootstrap_owner.py
Idempotent: re-running keeps the existing TOTP enrollment and only repairs the
password hash / role / status to match configuration.
"""

from __future__ import annotations

import _paths  # noqa: F401
from app.config import get_settings
from app.db import get_session_factory, init_db
from app.security import hash_password, normalize_phone
from rg_db.models import User
from sqlalchemy import select
from sqlalchemy.orm import Session


def bootstrap_owner(db: Session) -> User:
    settings = get_settings()
    email = settings.bootstrap_owner_email.strip().lower()
    phone = normalize_phone(settings.bootstrap_owner_phone)
    password = settings.bootstrap_owner_password
    if not email or not password or len(password) < 10:
        raise SystemExit("BOOTSTRAP_OWNER_EMAIL and a password of at least 10 characters are required.")
    user = db.scalar(select(User).where(User.email == email))
    matched_by_phone = False
    if user is None:
        user = db.scalar(select(User).where(User.phone == phone))
        matched_by_phone = user is not None
        if user is not None and user.role not in ("OWNER", "SUPER_ADMIN"):
            raise SystemExit(
                "BOOTSTRAP_OWNER_PHONE already belongs to a non-owner account. "
                "Choose a different phone number; no account was changed."
            )
    if user is None:
        user = User(
            full_name=settings.bootstrap_owner_name,
            email=email,
            phone=phone,
            role="SUPER_ADMIN",
            status="ACTIVE",
            password_hash=hash_password(password),
        )
        db.add(user)
        db.flush()
        print(f"Created bootstrap owner {email} (SUPER_ADMIN).")
    else:
        if not user.phone:
            phone_owner = db.scalar(select(User).where(User.phone == phone))
            if phone_owner is not None and phone_owner.id != user.id:
                raise SystemExit(
                    "BOOTSTRAP_OWNER_PHONE already belongs to another account. "
                    "Choose a different phone number; no account was changed."
                )
        if matched_by_phone and not user.email:
            user.email = email
        user.role = "SUPER_ADMIN"
        user.status = "ACTIVE"
        user.password_hash = hash_password(password)
        if not user.phone:
            user.phone = phone
        login_email = user.email or email
        if matched_by_phone:
            print(
                f"Updated bootstrap owner {login_email} (SUPER_ADMIN) by configured phone. "
                "Email and TOTP enrollment unchanged."
            )
        else:
            print(f"Updated bootstrap owner {login_email} (SUPER_ADMIN). TOTP enrollment unchanged.")
    return user


def main() -> None:
    settings = get_settings()
    if settings.is_production or settings.is_test:
        raise SystemExit(f"bootstrap_owner refuses to run with APP_ENV={settings.app_env}.")
    init_db(settings.database())
    db = get_session_factory()()
    try:
        bootstrap_owner(db)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
