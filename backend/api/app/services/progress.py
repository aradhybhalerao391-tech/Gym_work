"""Fitness progress entries and private progress photos."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from rg_db.models import FileObject, MemberProfile, ProgressEntry, ProgressPhoto, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import providers
from ..common import write_audit
from ..config import get_settings
from ..errors import conflict, forbidden, not_found, unprocessable
from ..timeutil import ist_today, utcnow

MEASURES = ("weight_kg", "waist_cm", "chest_cm", "hips_cm", "arms_cm", "body_fat_pct")
LIMITS = {
    "weight_kg": (20, 400),
    "waist_cm": (30, 250),
    "chest_cm": (40, 250),
    "hips_cm": (40, 250),
    "arms_cm": (10, 100),
    "body_fat_pct": (2, 70),
}


def _validate_measures(values: dict[str, Any]) -> None:
    for field in MEASURES:
        v = values.get(field)
        if v is None:
            continue
        lo, hi = LIMITS[field]
        if not (lo <= float(v) <= hi):
            raise unprocessable("INVALID_MEASUREMENT", f"{field.replace('_', ' ')} must be between {lo} and {hi}.")


def _validate_date(recorded_on: date) -> date:
    today = ist_today()
    if recorded_on > today:
        raise unprocessable("INVALID_DATE", "Date cannot be in the future.")
    if recorded_on < today - timedelta(days=3650):
        raise unprocessable("INVALID_DATE", "Date is too far in the past.")
    return recorded_on


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value)).quantize(Decimal("0.01")) if value is not None else None


def get_entry(db: Session, member_id: uuid.UUID, entry_id: uuid.UUID) -> ProgressEntry:
    e = db.get(ProgressEntry, entry_id)
    if e is None or e.member_user_id != member_id:
        raise not_found("Progress entry not found.")
    return e


def create_entry(db: Session, member: User, data: dict[str, Any]) -> ProgressEntry:
    day = _validate_date(data.get("entry_date") or ist_today())
    existing = db.scalar(select(ProgressEntry).where(ProgressEntry.member_user_id == member.id, ProgressEntry.entry_date == day))
    if existing is not None:
        raise conflict("ENTRY_EXISTS", "A progress entry already exists for that date. Edit it instead.", {"id": str(existing.id)})
    values = {k: _decimal(data.get(k)) for k in MEASURES}
    if all(v is None for v in values.values()) and not (data.get("notes") or "").strip():
        raise unprocessable("EMPTY_ENTRY", "Record at least one measurement or a note.")
    _validate_measures(values)
    entry = ProgressEntry(member_user_id=member.id, entry_date=day, notes=(data.get("notes") or "").strip() or None, **values)
    db.add(entry)
    db.flush()
    return entry


def update_entry(db: Session, member: User, entry: ProgressEntry, data: dict[str, Any]) -> ProgressEntry:
    if "entry_date" in data and data["entry_date"] is not None and data["entry_date"] != entry.entry_date:
        day = _validate_date(data["entry_date"])
        clash = db.scalar(select(ProgressEntry).where(ProgressEntry.member_user_id == member.id, ProgressEntry.entry_date == day, ProgressEntry.id != entry.id))
        if clash is not None:
            raise conflict("ENTRY_EXISTS", "A progress entry already exists for that date.")
        entry.entry_date = day
    values = {}
    for k in MEASURES:
        if k in data:
            values[k] = _decimal(data[k])
            setattr(entry, k, values[k])
    _validate_measures(values)
    if "notes" in data:
        entry.notes = (data["notes"] or "").strip() or None
    entry.updated_at = utcnow()
    db.flush()
    return entry


def delete_entry(db: Session, member: User, entry: ProgressEntry) -> None:
    db.delete(entry)
    db.flush()


def _change(first, last) -> float | None:
    if first is None or last is None:
        return None
    return round(float(last) - float(first), 2)


def progress_payload(db: Session, member_id: uuid.UUID, date_from: date | None = None, date_to: date | None = None) -> dict[str, Any]:
    stmt = select(ProgressEntry).where(ProgressEntry.member_user_id == member_id)
    if date_from:
        stmt = stmt.where(ProgressEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(ProgressEntry.entry_date <= date_to)
    entries = list(db.scalars(stmt.order_by(ProgressEntry.entry_date)).all())
    first, last = (entries[0], entries[-1]) if entries else (None, None)
    summary: dict[str, Any] = {"entries": len(entries)}
    if first and last:
        summary["first_date"] = first.entry_date.isoformat()
        summary["last_date"] = last.entry_date.isoformat()
        for k in MEASURES:
            fv = getattr(first, k)
            lv = getattr(last, k)
            # Use the first/last non-null value for that measure.
            if fv is None:
                fv = next((getattr(e, k) for e in entries if getattr(e, k) is not None), None)
            if lv is None:
                lv = next((getattr(e, k) for e in reversed(entries) if getattr(e, k) is not None), None)
            summary[f"{k}_change"] = _change(fv, lv)
    else:
        for k in MEASURES:
            summary[f"{k}_change"] = None
    return {"data": entries, "summary": summary, "empty": not entries}


def _photo_url(photo: ProgressPhoto, user_id: uuid.UUID) -> str:
    return providers.sign_private_file(get_settings(), str(photo.file_id), str(user_id))


def _validate_photo_file(db: Session, member: User, file_id: uuid.UUID) -> FileObject:
    f = db.get(FileObject, file_id)
    if f is None or f.owner_user_id != member.id or f.purpose != "PROGRESS_PHOTO" or f.status != "READY":
        raise unprocessable("INVALID_PHOTO", "Upload a progress photo first, then attach it.")
    return f


def create_photo(db: Session, member: User, *, file_id: uuid.UUID, taken_on: date | None, pose: str) -> ProgressPhoto:
    _validate_photo_file(db, member, file_id)
    day = _validate_date(taken_on or ist_today())
    pose = (pose or "FRONT").upper()
    if pose not in ("FRONT", "SIDE", "BACK", "OTHER"):
        raise unprocessable("INVALID_POSE", "Pose must be FRONT, SIDE, BACK or OTHER.")
    photo = ProgressPhoto(member_user_id=member.id, file_id=file_id, pose=pose, taken_on=day)
    db.add(photo)
    db.flush()
    return photo


def list_photos(db: Session, member_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ProgressPhoto).where(ProgressPhoto.member_user_id == member_id, ProgressPhoto.deleted_at.is_(None)).order_by(ProgressPhoto.taken_on.desc(), ProgressPhoto.created_at.desc())
    ).all()
    return [
        {
            "id": str(p.id),
            "file_id": str(p.file_id),
            "pose": p.pose,
            "taken_on": p.taken_on.isoformat(),
            "url": _photo_url(p, member_id),
            "expires_in": get_settings().storage_signed_url_ttl_seconds,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in rows
    ]


def get_own_photo(db: Session, member_id: uuid.UUID, photo_id: uuid.UUID) -> ProgressPhoto:
    p = db.get(ProgressPhoto, photo_id)
    if p is None or p.member_user_id != member_id or p.deleted_at is not None:
        raise not_found("Photo not found.")
    return p


def delete_photo(db: Session, member_id: uuid.UUID, photo: ProgressPhoto) -> None:
    photo.deleted_at = utcnow()
    db.flush()


def photo_url(db: Session, member_id: uuid.UUID, photo: ProgressPhoto) -> dict[str, Any]:
    return {"url": _photo_url(photo, member_id), "expires_in": get_settings().storage_signed_url_ttl_seconds}


# ---------------------------------------------------------------------------
# Owner access (gated on member's explicit progress_sharing setting)
# ---------------------------------------------------------------------------


def owner_progress(db: Session, owner: User, member_id: uuid.UUID, *, request_id: str | None = None, ip: str | None = None) -> dict[str, Any]:
    member = db.get(User, member_id)
    profile = db.get(MemberProfile, member_id)
    if member is None or member.role != "MEMBER" or profile is None:
        raise not_found("Member not found.")
    payload = progress_payload(db, member_id)
    if profile.progress_sharing not in ("SUMMARY", "PHOTOS"):
        write_audit(
            db,
            owner,
            "member.progress_access_denied",
            entity_type="user",
            entity_id=member_id,
            after={"progress_sharing": profile.progress_sharing},
            request_id=request_id,
            ip=ip,
        )
        # The denial audit must survive the 403 rollback.
        db.commit()
        raise forbidden("This member has not shared progress data with the gym team.", "PROGRESS_PRIVATE")
    photos = []
    if profile.progress_sharing == "PHOTOS":
        rows = db.scalars(
            select(ProgressPhoto).where(ProgressPhoto.member_user_id == member_id, ProgressPhoto.deleted_at.is_(None)).order_by(ProgressPhoto.taken_on.desc())
        ).all()
        for p in rows:
            photos.append(
                {
                    "id": str(p.id),
                    "pose": p.pose,
                    "taken_on": p.taken_on.isoformat(),
                    "url": providers.sign_private_file(get_settings(), str(p.file_id), str(owner.id)),
                    "expires_in": get_settings().storage_signed_url_ttl_seconds,
                }
            )
    write_audit(
        db,
        owner,
        "member.progress_viewed",
        entity_type="user",
        entity_id=member_id,
        after={"progress_sharing": profile.progress_sharing, "entries": len(payload["data"]), "photos": len(photos)},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return {**payload, "progress_sharing": profile.progress_sharing, "photos": photos}


def owner_photo_url(db: Session, owner: User, member_id: uuid.UUID, photo_id: uuid.UUID, *, request_id: str | None = None, ip: str | None = None) -> dict[str, Any]:
    profile = db.get(MemberProfile, member_id)
    if profile is None:
        raise not_found("Member not found.")
    if profile.progress_sharing != "PHOTOS":
        raise forbidden("This member has not shared progress photos.", "PHOTOS_NOT_SHARED")
    photo = get_own_photo(db, member_id, photo_id)
    write_audit(
        db,
        owner,
        "member.progress_photo_accessed",
        entity_type="member_progress_photo",
        entity_id=photo.id,
        after={"member_user_id": str(member_id)},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return {
        "url": providers.sign_private_file(get_settings(), str(photo.file_id), str(owner.id)),
        "expires_in": get_settings().storage_signed_url_ttl_seconds,
    }
