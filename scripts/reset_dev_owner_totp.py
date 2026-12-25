"""Reset one owner's TOTP enrollment for an explicitly confirmed local recovery."""

from __future__ import annotations

import argparse

import _paths  # noqa: F401
from app.common import write_audit
from app.config import get_settings
from app.db import get_session_factory, init_db
from app.timeutil import utcnow
from rg_db.models import OwnerLoginChallenge, User
from rg_db.models import Session as AuthSession
from sqlalchemy import select
from sqlalchemy.orm import Session


def reset_owner_totp(db: Session, user: User) -> tuple[int, int]:
    if user.role not in ("OWNER", "SUPER_ADMIN"):
        raise ValueError("TOTP recovery target must be an owner account.")

    now = utcnow()
    totp_was_enrolled = user.totp_secret_enc is not None and user.totp_enrolled_at is not None
    active_sessions = db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.audience == "OWNER",
            AuthSession.revoked_at.is_(None),
        )
    ).all()
    pending_challenges = db.scalars(
        select(OwnerLoginChallenge).where(
            OwnerLoginChallenge.user_id == user.id,
            OwnerLoginChallenge.consumed_at.is_(None),
        )
    ).all()

    user.totp_secret_enc = None
    user.totp_enrolled_at = None
    user.reauthenticated_at = None
    for auth_session in active_sessions:
        auth_session.revoked_at = now
    for challenge in pending_challenges:
        challenge.consumed_at = now

    write_audit(
        db,
        None,
        "owner.totp_reset_dev",
        entity_type="user",
        entity_id=user.id,
        reason="Explicitly confirmed local development account recovery.",
        before={"totp_enrolled": totp_was_enrolled},
        after={
            "totp_enrolled": False,
            "owner_sessions_revoked": len(active_sessions),
            "pending_challenges_invalidated": len(pending_challenges),
        },
        request_id=f"local-dev-totp-reset:{user.id}",
        ip="127.0.0.1",
    )
    return len(active_sessions), len(pending_challenges)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, help="Exact email of the local owner account to recover.")
    parser.add_argument("--confirm", action="store_true", help="Confirm clearing this account's TOTP enrollment.")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.is_development:
        raise SystemExit("TOTP recovery is allowed only with APP_ENV=development.")
    if not args.confirm:
        parser.error("TOTP recovery requires --confirm.")

    email = args.email.strip().lower()
    init_db(settings.database())
    db = get_session_factory()()
    try:
        user = db.scalar(
            select(User)
            .where(
                User.email == email,
                User.role.in_(("OWNER", "SUPER_ADMIN")),
            )
            .with_for_update()
        )
        if user is None:
            raise SystemExit(f"No owner account found for {email}.")
        sessions_revoked, challenges_invalidated = reset_owner_totp(db, user)
        db.commit()
        print(
            f"Reset TOTP enrollment for {email}; revoked {sessions_revoked} owner session(s) "
            f"and invalidated {challenges_invalidated} pending login challenge(s)."
        )
        print("The next password login will issue a new authenticator enrollment.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
