"""Development seed data for ROYAL GYM.

Refuses to run in production/test. Base seed (idempotent):
  * bootstrap owner account
  * brand source files in public storage (original bytes preserved)
  * ROYAL GYM Tee product with raw source photos + variants and stock
  * original gym mottos (not attributed to real people), knowledge articles, a welcome announcement

`--demo` additionally creates clearly-labelled demo members, offline payments,
70 days of verified attendance history (enough for the crowd ML pipeline) and a
few reports/progress rows so every owner screen can be exercised locally.
"""

from __future__ import annotations

import argparse
import random
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import _paths  # noqa: F401
from app import providers
from app.config import ROOT, get_settings
from app.db import get_session_factory, init_db
from app.security import normalize_phone
from app.services import billing
from app.services import progress as progress_service
from app.services import reports as reports_service
from app.services import workouts as workout_service
from app.timeutil import IST, ist_today, utcnow
from bootstrap_owner import bootstrap_owner
from rg_db.models import (
    Announcement,
    Attendance,
    FileObject,
    KnowledgeArticle,
    MemberProfile,
    Product,
    ProductImage,
    ProductVariant,
    Quote,
    User,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

ASSETS = ROOT / "assets" / "brand" / "source"


def _require_dev() -> None:
    settings = get_settings()
    if settings.is_production or settings.is_test:
        raise SystemExit(f"seed_dev refuses to run with APP_ENV={settings.app_env}.")


def _ensure_public_file(db: Session, owner: User, *, key: str, source: Path, purpose: str, content_type: str, alt_name: str) -> FileObject:
    settings = get_settings()
    existing = db.scalar(select(FileObject).where(FileObject.object_key == key))
    data = source.read_bytes()
    providers.storage_put(settings, settings.storage_public_bucket, key, data, content_type)
    if existing is None:
        existing = FileObject(
            owner_user_id=owner.id,
            purpose=purpose,
            bucket=settings.storage_public_bucket,
            object_key=key,
            original_name=alt_name,
            content_type=content_type,
            size_bytes=len(data),
            status="READY",
            is_public=True,
        )
        db.add(existing)
    else:
        existing.size_bytes = len(data)
        existing.status = "READY"
        existing.is_public = True
        existing.deleted_at = None
    db.flush()
    return existing


def seed_base(db: Session) -> None:
    owner = bootstrap_owner(db)

    # Brand source files (original bytes, untouched).
    for key, fname in (("brand/logo.jpeg", "logo.jpeg"), ("brand/tshirt-front.jpeg", "tshirt-front.jpeg"), ("brand/tshirt-back.jpeg", "tshirt-back.jpeg")):
        _ensure_public_file(db, owner, key=key, source=ASSETS / fname, purpose="BRAND_DERIVATIVE", content_type="image/jpeg", alt_name=fname)

    # Merchandise: raw source photos stay labelled as raw.
    front = _ensure_public_file(db, owner, key="products/royal-gym-tee/front-raw.jpeg", source=ASSETS / "tshirt-front.jpeg", purpose="PRODUCT_IMAGE", content_type="image/jpeg", alt_name="tshirt-front.jpeg")
    back = _ensure_public_file(db, owner, key="products/royal-gym-tee/back-raw.jpeg", source=ASSETS / "tshirt-back.jpeg", purpose="PRODUCT_IMAGE", content_type="image/jpeg", alt_name="tshirt-back.jpeg")
    product = db.scalar(select(Product).where(Product.slug == "royal-gym-tee"))
    if product is None:
        product = Product(
            slug="royal-gym-tee",
            name="ROYAL GYM Tee",
            description=(
                "Heavyweight cotton training tee cut in the club's black and gold palette. "
                "The ROYAL GYM crest sits at the chest and the wordmark runs across the back. "
                "Sizes S–XXL; reserve online and pay at the gym desk when you collect."
            ),
            active=True,
        )
        db.add(product)
        db.flush()
    for file_obj, alt, primary in ((front, "ROYAL GYM Tee - raw front photo (front print)", True), (back, "ROYAL GYM Tee - raw back photo (print is upside down in the source)", False)):
        has = db.scalar(select(ProductImage.id).where(ProductImage.product_id == product.id, ProductImage.file_id == file_obj.id))
        if has is None:
            db.add(ProductImage(product_id=product.id, file_id=file_obj.id, alt_text=alt, is_primary=primary))
    for size in ("S", "M", "L", "XL", "XXL"):
        sku = f"RG-TEE-{size}"
        if db.scalar(select(ProductVariant.id).where(ProductVariant.sku == sku)) is None:
            db.add(ProductVariant(product_id=product.id, size=size, sku=sku, price=Decimal("799.00"), stock_on_hand=12, stock_reserved=0, active=True))
    db.flush()

    if db.scalar(select(Quote.id).limit(1)) is None:
        db.add_all(
            [
                Quote(
                    text_en="Discipline is the workout you never skip.",
                    text_hi="अनुशासन वह कसरत है जिसे आप कभी नहीं छोड़ते।",
                    text_mr="शिस्त हा तो व्यायाम आहे जो तुम्ही कधीही वगळत नाही.",
                    text_hinglish="Discipline hi wo workout hai jo aap kabhi skip nahi karte.",
                    author="ROYAL GYM",
                    source="Gym floor motto",
                    license="Owned by ROYAL GYM",
                    active=True,
                ),
                Quote(
                    text_en="Show up for the version of you that is still being built.",
                    text_hi="अपने उस रूप के लिए आओ जो अभी बन रहा है।",
                    text_mr="स्वतःच्या अशा आवृत्तीसाठी या जी अजून घडत आहे.",
                    text_hinglish="Us version ke liye aao jo abhi ban raha hai.",
                    author="ROYAL GYM",
                    source="Gym floor motto",
                    license="Owned by ROYAL GYM",
                    active=True,
                ),
                Quote(
                    text_en="One more rep. One more day. That is the whole secret.",
                    text_hi="एक और रेप। एक और दिन। यही पूरा राज़ है।",
                    text_mr="आणखी एक रेप. आणखी एक दिवस. हेच संपूर्ण रहस्य.",
                    text_hinglish="Ek aur rep. Ek aur din. Bas yahi poora secret hai.",
                    author="ROYAL GYM",
                    source="Gym floor motto",
                    license="Owned by ROYAL GYM",
                    active=True,
                ),
            ]
        )

    articles = [
        (
            "how-qr-check-in-works",
            "How QR check-in works",
            "ATTENDANCE",
            "Scan the live QR displayed at the gym desk using Attendance -> Check in, or type the short code shown below the QR. Each QR refreshes every minute, so an expired code is rejected. Self-reported visits after the cut-off are saved as SELF_REPORTED and never count as verified attendance or streaks.",
        ),
        (
            "membership-plans-and-renewal",
            "Membership plans, expiry and renewal",
            "MEMBERSHIP",
            "ROYAL GYM offers a Monthly plan (Rs 700 for 30 days) and a Quarterly plan (Rs 2,000 for 90 days). Renewing while active extends your membership from the current end date. Paying after expiry starts a new membership from the payment date. Reminders appear 7, 3 and 1 days before expiry.",
        ),
        (
            "progress-privacy",
            "Who can see my progress and photos?",
            "PRIVACY",
            "Progress entries and photos are PRIVATE by default. In Profile -> Preferences you can choose SUMMARY (owners can see measurements, not photos) or PHOTOS (owners can request short-lived photo links). Every owner view of your progress is logged and you can see access in your notification/audit history.",
        ),
        (
            "merchandise-pickup",
            "How merchandise reservations and pickup work",
            "MERCHANDISE",
            "Choose a size in Merchandise to reserve a tee. Stock is held for 72 hours. Pay at the gym desk and staff will mark the order paid; your order then moves to ready for pickup. Reservations that are not collected in time are released back to stock.",
        ),
    ]
    for slug, title, category, body in articles:
        if db.scalar(select(KnowledgeArticle.id).where(KnowledgeArticle.slug == slug)) is None:
            db.add(KnowledgeArticle(slug=slug, title=title, category=category, language="EN", body=body, published=True))

    if db.scalar(select(Announcement.id).limit(1)) is None:
        db.add(
            Announcement(
                title="Welcome to ROYAL GYM",
                body="Scan the desk QR to verify your visit, check your membership status and raise any facility issue from the app. The team reads every report.",
                audience="MEMBER",
                active=True,
                created_by=owner.id,
            )
        )
    db.flush()


DEMO_PHONE_PREFIX = "90000000"


def seed_demo(db: Session) -> None:
    owner = db.scalar(select(User).where(User.role == "SUPER_ADMIN"))
    assert owner is not None
    rng = random.Random(42)
    today = ist_today()
    plans = ["MONTHLY", "QUARTERLY"]
    names = [
        "Aarav Demo", "Vivaan Demo", "Aditya Demo", "Vihaan Demo", "Arjun Demo", "Sai Demo", "Reyansh Demo", "Krishna Demo",
        "Ishaan Demo", "Rohan Demo", "Ananya Demo", "Diya Demo", "Saanvi Demo", "Aanya Demo", "Myra Demo", "Aadhya Demo",
        "Kiara Demo", "Anika Demo", "Navya Demo", "Ira Demo", "Kabir Demo", "Ayaan Demo", "Dhruv Demo", "Rudra Demo",
    ]
    members: list[User] = []
    created = 0
    for idx, name in enumerate(names, start=1):
        phone = normalize_phone(f"{DEMO_PHONE_PREFIX}{idx:02d}")
        user = db.scalar(select(User).where(User.phone == phone))
        if user is None:
            joined = utcnow() - timedelta(days=70 - (idx % 20))
            user = User(full_name=name, phone=phone, role="MEMBER", status="ACTIVE", created_at=joined)
            db.add(user)
            db.flush()
            db.add(MemberProfile(user_id=user.id, language="EN", leaderboard_opt_in=idx % 3 == 0, leaderboard_name=(f"{name.split()[0]} D{idx:02d}" if idx % 3 == 0 else None)))
            created += 1
        members.append(user)
    db.flush()

    if created:
        for idx, user in enumerate(members):
            plan = plans[idx % 2]
            paid_on = today - timedelta(days=(idx % 25))
            try:
                billing.record_offline_payment(
                    db,
                    owner,
                    member_user_id=user.id,
                    plan_code=plan,
                    method="CASH",
                    reference=f"DEMO-{idx + 1:03d}",
                    paid_on=paid_on,
                    amount_override=None,
                    note="Demo seed payment (development data).",
                    request_id="seed-demo",
                    ip="127.0.0.1",
                )
            except Exception as exc:  # pragma: no cover - only when re-running partially
                print(f"Skipping demo payment for {user.full_name}: {exc}")

    # 70 days of verified attendance, shaped by weekday/hour patterns so ML learns something real.
    has_attendance = db.scalar(select(Attendance.id).where(Attendance.member_user_id == members[0].id).limit(1))
    if has_attendance is None:
        hour_weights = {6: 6, 7: 9, 8: 8, 9: 5, 10: 3, 11: 2, 12: 2, 13: 2, 14: 1, 15: 2, 16: 4, 17: 8, 18: 10, 19: 10, 20: 8, 21: 4}
        hours = list(hour_weights.keys())
        weights = [hour_weights[h] for h in hours]
        inserted = 0
        for offset in range(69, -1, -1):
            day = today - timedelta(days=offset)
            weekday = day.weekday()  # Monday=0
            day_factor = {0: 0.85, 1: 0.9, 2: 0.88, 3: 0.85, 4: 0.8, 5: 0.6, 6: 0.5}[weekday]
            for user in members:
                # Demo attendance is only plausible once the member joined.
                joined_day = (user.created_at.astimezone(IST).date() if user.created_at else day)
                if day < joined_day:
                    continue
                if rng.random() > 0.62 * day_factor:
                    continue
                hour = rng.choices(hours, weights=weights, k=1)[0]
                minute = rng.randint(0, 59)
                local = datetime.combine(day, time(hour, minute), tzinfo=IST)
                db.add(
                    Attendance(
                        member_user_id=user.id,
                        business_date=day,
                        status="VERIFIED",
                        method="QR",
                        checked_in_at=local.astimezone(UTC),
                    )
                )
                inserted += 1
        print(f"Inserted {inserted} demo verified attendance rows over 70 days.")
        db.flush()

    # A couple of demo reports / progress rows / workout split for UI exercise.
    if not db.scalar(select(Attendance.id).where(Attendance.status == "SELF_REPORTED").limit(1)):
        # Pick a recent day where this member has no verified row so the demo self-report is realistic.
        for back in range(2, 10):
            day = today - timedelta(days=back)
            exists = db.scalar(select(Attendance.id).where(Attendance.member_user_id == members[1].id, Attendance.business_date == day))
            if exists is None:
                local = datetime.combine(day, time(19, 30), tzinfo=IST)
                # Only add if the member had already joined by then.
                if members[1].created_at is None or members[1].created_at.astimezone(IST).date() <= day:
                    db.add(Attendance(member_user_id=members[1].id, business_date=day, status="SELF_REPORTED", method="SELF_REPORT", checked_in_at=local.astimezone(UTC), notes="Demo seed self-report (not verified)."))
                    db.flush()
                break

    from rg_db.models import ProblemReport

    if db.scalar(select(ProblemReport.id).limit(1)) is None:
        reports_service.create_report(
            db,
            members[2],
            category="EQUIPMENT",
            subject="Treadmill #3 belt slipping (demo)",
            description="Demo seed report: the belt on treadmill 3 slips when running faster than 10 km/h.",
            request_id="seed-demo",
            ip="127.0.0.1",
        )
        r2 = reports_service.create_report(
            db,
            members[3],
            category="HYGIENE",
            subject="Shower area floor wet (demo)",
            description="Demo seed report: the shower area floor stays wet through the evening.",
            request_id="seed-demo",
            ip="127.0.0.1",
        )
        reports_service.update_report(db, owner, r2, status="RESOLVED", response="Mopping rounds moved to every 90 minutes in the evening. Thank you for reporting.", request_id="seed-demo", ip="127.0.0.1")

    if not progress_service.progress_payload(db, members[4].id)["data"]:
        base_day = today - timedelta(days=56)
        for i in range(0, 9):
            d = base_day + timedelta(days=7 * i)
            if d > today:
                break
            progress_service.create_entry(
                db,
                members[4],
                {"entry_date": d, "weight_kg": round(82.5 - 0.7 * i, 1), "waist_cm": round(92.0 - 0.8 * i, 1), "chest_cm": round(101.0 + 0.3 * i, 1), "body_fat_pct": round(24.0 - 0.5 * i, 1), "notes": "Demo seed measurement."},
            )

    if not workout_service.list_splits(db, members[5].id):
        try:
            workout_service.generate_split(db, members[5], available_days=[0, 1, 2, 3, 4, 5], days_per_week=4, avoid_consecutive=True, request_id="seed-demo", ip="127.0.0.1")
        except Exception as exc:  # pragma: no cover
            print(f"Skipping demo workout split: {exc}")
    db.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed development data for ROYAL GYM.")
    parser.add_argument("--demo", action="store_true", help="Also create clearly-labelled demo members, payments and attendance history.")
    args = parser.parse_args()
    _require_dev()
    settings = get_settings()
    init_db(settings.database())
    db = get_session_factory()()
    try:
        seed_base(db)
        if args.demo:
            seed_demo(db)
        db.commit()
        print("Seed complete." + (" (base + demo)" if args.demo else " (base only)"))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
