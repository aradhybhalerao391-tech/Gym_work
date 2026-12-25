"""Progress entries and private progress photos."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member, require_owner
from ..serializers import dt, progress_entry_out
from ..services import progress as svc

router = APIRouter(tags=["progress"])


# ---------------------------------------------------------------------------
# Member
# ---------------------------------------------------------------------------


def _range(date_from: date | None, date_to: date | None) -> tuple[date | None, date | None]:
    if date_from and date_to and date_from > date_to:
        from ..errors import unprocessable

        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    return date_from, date_to


@router.get("/me/progress")
def my_progress(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    _range(date_from, date_to)
    payload = svc.progress_payload(db, ctx.user.id, date_from, date_to)
    return {
        "data": [progress_entry_out(e) for e in payload["data"]],
        "summary": payload["summary"],
        "empty": payload["empty"],
    }


class EntryBody(BaseModel):
    entry_date: date | None = None
    recorded_on: date | None = None
    weight_kg: float | None = None
    body_fat_pct: float | None = None
    chest_cm: float | None = None
    waist_cm: float | None = None
    hips_cm: float | None = None
    arms_cm: float | None = None
    notes: str | None = Field(default=None, max_length=1000)


def _entry_values(body: EntryBody, *, partial: bool = False) -> dict[str, Any]:
    raw = body.model_dump(exclude_unset=partial)
    out: dict[str, Any] = {}
    if not partial:
        out["entry_date"] = body.entry_date or body.recorded_on
        for k in ("weight_kg", "body_fat_pct", "chest_cm", "waist_cm", "hips_cm", "arms_cm", "notes"):
            out[k] = getattr(body, k)
        return out
    if "entry_date" in raw or "recorded_on" in raw:
        out["entry_date"] = body.entry_date or body.recorded_on
    for k in ("weight_kg", "body_fat_pct", "chest_cm", "waist_cm", "hips_cm", "arms_cm", "notes"):
        if k in raw:
            out[k] = getattr(body, k)
    return out


@router.post("/me/progress", status_code=201)
def create_entry(body: EntryBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    entry = svc.create_entry(db, ctx.user, _entry_values(body))
    from ..common import write_audit

    write_audit(db, ctx.user, "progress.entry_created", entity_type="progress_entry", entity_id=entry.id, after={"entry_date": entry.entry_date.isoformat()}, request_id=request_id(request), ip=client_ip(request))
    return progress_entry_out(entry)


@router.patch("/me/progress/{entry_id}")
def update_entry(entry_id: uuid.UUID, body: EntryBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    entry = svc.get_entry(db, ctx.user.id, entry_id)
    entry = svc.update_entry(db, ctx.user, entry, _entry_values(body, partial=True))
    return progress_entry_out(entry)


@router.delete("/me/progress/{entry_id}", status_code=204)
def delete_entry(entry_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> Response:
    entry = svc.get_entry(db, ctx.user.id, entry_id)
    from ..common import write_audit

    write_audit(db, ctx.user, "progress.entry_deleted", entity_type="progress_entry", entity_id=entry.id, request_id=request_id(request), ip=client_ip(request))
    svc.delete_entry(db, ctx.user, entry)
    return Response(status_code=204)


@router.get("/me/progress/photos")
def my_photos(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {"data": svc.list_photos(db, ctx.user.id)}


class PhotoBody(BaseModel):
    file_id: uuid.UUID
    taken_on: date | None = None
    pose: str = Field(default="FRONT", max_length=16)


@router.post("/me/progress/photos", status_code=201)
def add_photo(body: PhotoBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    photo = svc.create_photo(db, ctx.user, file_id=body.file_id, taken_on=body.taken_on, pose=body.pose)
    from ..common import write_audit

    write_audit(db, ctx.user, "progress.photo_added", entity_type="progress_photo", entity_id=photo.id, after={"pose": photo.pose, "taken_on": photo.taken_on.isoformat()}, request_id=request_id(request), ip=client_ip(request))
    from .. import providers
    from ..config import get_settings

    return {
        "id": str(photo.id),
        "file_id": str(photo.file_id),
        "pose": photo.pose,
        "taken_on": photo.taken_on.isoformat(),
        "url": providers.sign_private_file(get_settings(), str(photo.file_id), str(ctx.user.id)),
        "expires_in": get_settings().storage_signed_url_ttl_seconds,
    }


@router.get("/me/progress/photos/{photo_id}/url")
def photo_url(photo_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    photo = svc.get_own_photo(db, ctx.user.id, photo_id)
    out = svc.photo_url(db, ctx.user.id, photo)
    out["expires_at"] = dt(__import__("datetime").datetime.now(__import__("datetime").timezone.utc) + __import__("datetime").timedelta(seconds=out["expires_in"]))
    return out


@router.delete("/me/progress/photos/{photo_id}", status_code=204)
def delete_photo(photo_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> Response:
    photo = svc.get_own_photo(db, ctx.user.id, photo_id)
    from ..common import write_audit

    write_audit(db, ctx.user, "progress.photo_deleted", entity_type="progress_photo", entity_id=photo.id, request_id=request_id(request), ip=client_ip(request))
    svc.delete_photo(db, ctx.user.id, photo)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Owner (gated by member's progress_sharing)
# ---------------------------------------------------------------------------


@router.get("/owner/members/{member_id}/progress")
def owner_member_progress(member_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    payload = svc.owner_progress(db, ctx.user, member_id, request_id=request_id(request), ip=client_ip(request))
    return {
        "data": [progress_entry_out(e) for e in payload["data"]],
        "summary": payload["summary"],
        "empty": payload["empty"],
        "progress_sharing": payload["progress_sharing"],
        "photos": payload["photos"],
    }


@router.get("/owner/members/{member_id}/progress/photos/{photo_id}/url")
def owner_photo_url(member_id: uuid.UUID, photo_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = svc.owner_photo_url(db, ctx.user, member_id, photo_id, request_id=request_id(request), ip=client_ip(request))
    return out
