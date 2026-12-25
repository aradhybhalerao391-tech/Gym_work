"""File upload intents, content upload, completion (EXIF-stripping), private/public serving."""

from __future__ import annotations

import io
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import FileObject
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import providers
from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, _load_auth, unauthorized, verify_csrf
from ..errors import AppError, forbidden, not_found, unprocessable
from ..providers import mime_allowed, new_storage_key, public_file_url, sign_private_file, verify_private_file_signature
from ..timeutil import utcnow

router = APIRouter(tags=["files"])

MEMBER_PURPOSES = {"MEMBER_PHOTO", "PROGRESS_PHOTO", "REPORT_ATTACHMENT"}
OWNER_PURPOSES = {"PRODUCT_IMAGE", "PRODUCT_MODEL", "QUOTE_IMAGE", "BRAND_DERIVATIVE", "EXPORT"}
PUBLIC_PURPOSES = {"PRODUCT_IMAGE", "PRODUCT_MODEL", "QUOTE_IMAGE", "BRAND_DERIVATIVE", "MEMBER_PHOTO"}

MAX_BYTES = {
    "MEMBER_PHOTO": 5 * 1024 * 1024,
    "PROGRESS_PHOTO": 5 * 1024 * 1024,
    "REPORT_ATTACHMENT": 5 * 1024 * 1024,
    "PRODUCT_IMAGE": 5 * 1024 * 1024,
    "PRODUCT_MODEL": 25 * 1024 * 1024,
    "QUOTE_IMAGE": 5 * 1024 * 1024,
    "BRAND_DERIVATIVE": 10 * 1024 * 1024,
    "EXPORT": 10 * 1024 * 1024,
}


def require_any(request: Request, db: Session = Depends(get_db, scope="function")) -> AuthContext:
    ctx = _load_auth(request, db, "MEMBER") or _load_auth(request, db, "OWNER")
    if ctx is None:
        raise unauthorized("Sign in to continue.")
    verify_csrf(request, ctx)
    return ctx


def file_dict(f: FileObject) -> dict[str, Any]:
    settings = get_settings()
    return {
        "id": str(f.id),
        "purpose": f.purpose,
        "original_name": f.original_name,
        "content_type": f.content_type,
        "size_bytes": f.size_bytes,
        "status": f.status,
        "is_public": f.is_public,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "public_url": public_file_url(settings, f.object_key) if f.is_public and f.status == "READY" else None,
    }


def _allowed_purposes(ctx: AuthContext) -> set[str]:
    return MEMBER_PURPOSES if ctx.audience == "MEMBER" else OWNER_PURPOSES


class UploadIntentBody(BaseModel):
    purpose: str = Field(min_length=3, max_length=32)
    filename: str = Field(min_length=1, max_length=200)
    content_type: str = Field(min_length=3, max_length=120)
    size_bytes: int = Field(gt=0)


@router.post("/files/upload-intents", status_code=201)
def create_upload_intent(body: UploadIntentBody, ctx: AuthContext = Depends(require_any), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    purpose = body.purpose.upper()
    if purpose not in _allowed_purposes(ctx):
        raise forbidden("This file purpose is not allowed for your role.", "PURPOSE_NOT_ALLOWED")
    content_type = body.content_type.lower().split(";")[0].strip()
    if not mime_allowed(content_type, purpose):
        raise unprocessable("UNSUPPORTED_FILE_TYPE", "That file type is not allowed for this upload.")
    limit = MAX_BYTES.get(purpose, 5 * 1024 * 1024)
    if body.size_bytes > limit:
        raise unprocessable("FILE_TOO_LARGE", f"File is too large. Maximum size is {limit // (1024 * 1024)} MB.")
    prefix = purpose.lower().replace("_", "-") + "s"
    key = new_storage_key(prefix, body.filename)
    bucket = settings.storage_public_bucket if purpose in PUBLIC_PURPOSES else settings.storage_private_bucket
    f = FileObject(
        owner_user_id=ctx.user.id,
        purpose=purpose,
        bucket=bucket,
        object_key=key,
        original_name=body.filename[:255],
        content_type=content_type,
        size_bytes=body.size_bytes,
        status="PENDING",
        is_public=purpose in PUBLIC_PURPOSES,
    )
    db.add(f)
    db.flush()
    return {
        "file_id": str(f.id),
        "upload_url": f"{settings.app_base_url.rstrip('/')}/api/v1/files/{f.id}/content",
        "method": "POST",
        "headers": {"Content-Type": content_type},
        "max_bytes": limit,
        "purpose": purpose,
    }


def _get_own_file(db: Session, ctx: AuthContext, file_id: uuid.UUID) -> FileObject:
    f = db.get(FileObject, file_id)
    if f is None:
        raise not_found("File not found.")
    if f.owner_user_id != ctx.user.id and ctx.audience != "OWNER":
        raise not_found("File not found.")
    return f


@router.post("/files/{file_id}/content")
async def upload_content(file_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_any), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    f = _get_own_file(db, ctx, file_id)
    if f.status != "PENDING":
        raise AppError(409, "FILE_ALREADY_COMPLETED", "This upload has already been completed.")
    limit = MAX_BYTES.get(f.purpose, 5 * 1024 * 1024)
    data = await request.body()
    if not data:
        raise unprocessable("EMPTY_FILE", "The uploaded file is empty.")
    if len(data) > limit:
        raise unprocessable("FILE_TOO_LARGE", f"File is too large. Maximum size is {limit // (1024 * 1024)} MB.")
    declared_ct = (request.headers.get("content-type") or f.content_type).split(";")[0].strip().lower()
    if declared_ct and declared_ct != f.content_type and declared_ct not in ("application/octet-stream",):
        raise unprocessable("CONTENT_TYPE_MISMATCH", "Uploaded content type does not match the upload intent.")
    providers.storage_put(settings, f.bucket, f.object_key, data, f.content_type)
    return {"received": len(data), "file_id": str(f.id)}


def _process_image(data: bytes, content_type: str) -> tuple[bytes, str]:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img.load()
        img = ImageOps.exif_transpose(img)
        out = io.BytesIO()
        if content_type == "image/png":
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            img.save(out, format="PNG", optimize=True)
        elif content_type == "image/webp":
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            img.save(out, format="WEBP", quality=86, method=4)
        else:
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(out, format="JPEG", quality=86, optimize=True)
            content_type = "image/jpeg"
        return out.getvalue(), content_type


@router.post("/files/{file_id}/complete")
def complete_upload(file_id: uuid.UUID, ctx: AuthContext = Depends(require_any), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    f = _get_own_file(db, ctx, file_id)
    if f.status == "READY":
        return file_dict(f)
    if f.status != "PENDING":
        raise AppError(409, "FILE_NOT_PENDING", "This file can no longer be completed.")
    data = providers.storage_read(settings, f.bucket, f.object_key)
    if data is None:
        raise AppError(422, "UPLOAD_MISSING", "No uploaded content was found. Upload the file first.")
    content_type = f.content_type
    if content_type in ("image/jpeg", "image/png", "image/webp"):
        try:
            data, content_type = _process_image(data, content_type)
        except Exception as exc:
            providers.storage_delete(settings, f.bucket, f.object_key)
            raise AppError(422, "INVALID_IMAGE", "The image could not be processed. Use a valid JPEG, PNG or WebP file.") from exc
        providers.storage_put(settings, f.bucket, f.object_key, data, content_type)
    elif f.purpose == "PRODUCT_MODEL":
        if len(data) < 12 or data[:4] != b"glTF":
            providers.storage_delete(settings, f.bucket, f.object_key)
            raise AppError(422, "INVALID_MODEL", "Only binary glTF (.glb) models are accepted.")
    elif f.purpose in ("REPORT_ATTACHMENT", "EXPORT", "BRAND_DERIVATIVE") and content_type == "application/pdf" and data[:5] != b"%PDF-":
        providers.storage_delete(settings, f.bucket, f.object_key)
        raise AppError(422, "INVALID_PDF", "The PDF file is invalid.")
    f.content_type = content_type
    f.size_bytes = len(data)
    f.status = "READY"
    db.flush()
    return {**file_dict(f), "upload_url": None}


@router.post("/files/{file_id}/abort", status_code=204)
def abort_upload(file_id: uuid.UUID, ctx: AuthContext = Depends(require_any), db: Session = Depends(get_db, scope="function")) -> Response:
    f = _get_own_file(db, ctx, file_id)
    if f.status == "PENDING":
        providers.storage_delete(get_settings(), f.bucket, f.object_key)
        f.status = "DELETED"
        f.deleted_at = utcnow()
    return Response(status_code=204)


@router.get("/files/public/{key:path}")
def get_public_file(key: str) -> Response:
    return serve_public(key)


@router.get("/files/private/{file_id}")
def get_private_file(
    file_id: uuid.UUID,
    request: Request,
    uid: str,
    exp: int,
    sig: str,
    db: Session = Depends(get_db, scope="function"),
) -> Response:
    return serve_private(request, file_id, uid, exp, sig, db)


@router.get("/files/{file_id}/url")
def file_signed_url(file_id: uuid.UUID, ctx: AuthContext = Depends(require_any), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    f = _get_own_file(db, ctx, file_id)
    if f.status != "READY" or f.deleted_at is not None:
        raise not_found("File not found.")
    if f.is_public:
        return {"url": public_file_url(settings, f.object_key), "expires_in": None}
    if ctx.audience == "OWNER" and f.owner_user_id != ctx.user.id:
        raise not_found("File not found.")
    return {"url": sign_private_file(settings, str(f.id), str(ctx.user.id)), "expires_in": settings.storage_signed_url_ttl_seconds}


@router.delete("/files/{file_id}", status_code=204)
def delete_file(file_id: uuid.UUID, ctx: AuthContext = Depends(require_any), db: Session = Depends(get_db, scope="function")) -> Response:
    from rg_db.models import (
        MemberProfile,
        ProblemReport,
        ProductImage,
        ProductModel,
        ProgressPhoto,
        Quote,
    )

    f = _get_own_file(db, ctx, file_id)
    referenced = any(
        [
            db.scalar(select(ProgressPhoto.id).where(ProgressPhoto.file_id == f.id, ProgressPhoto.deleted_at.is_(None))) is not None,
            db.scalar(select(ProblemReport.id).where(ProblemReport.attachment_file_id == f.id)) is not None,
            db.scalar(select(ProductImage.id).where(ProductImage.file_id == f.id)) is not None,
            db.scalar(select(ProductModel.id).where(ProductModel.file_id == f.id)) is not None,
            db.scalar(select(Quote.id).where(Quote.image_file_id == f.id)) is not None,
            db.scalar(select(MemberProfile.user_id).where(MemberProfile.photo_file_id == f.id)) is not None,
        ]
    )
    if referenced and f.status == "READY":
        raise AppError(409, "FILE_IN_USE", "This file is attached to a record and cannot be deleted here.")
    if f.status == "READY":
        providers.storage_delete(get_settings(), f.bucket, f.object_key)
    f.status = "DELETED"
    f.deleted_at = utcnow()
    db.flush()
    return Response(status_code=204)


def serve_public(key: str) -> Response:
    settings = get_settings()
    if ".." in key.split("/"):
        raise not_found("File not found.")
    data = providers.storage_read(settings, settings.storage_public_bucket, key)
    if data is None:
        raise not_found("File not found.")
    return Response(content=data, media_type=providers.storage_content_type(key), headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"})


def serve_private(request: Request, file_id: uuid.UUID, uid: str, exp: int, sig: str, db: Session) -> Response:
    settings = get_settings()
    if not verify_private_file_signature(settings, str(file_id), uid, exp, sig):
        raise AppError(403, "FILE_LINK_INVALID", "This file link is invalid or has expired.")
    ctx = _load_auth(request, db, "MEMBER") or _load_auth(request, db, "OWNER")
    if ctx is None or str(ctx.user.id) != uid:
        raise unauthorized("Sign in to view this file.")
    f = db.get(FileObject, file_id)
    if f is None or f.deleted_at is not None or f.status != "READY":
        raise not_found("File not found.")
    data = providers.storage_read(settings, f.bucket, f.object_key)
    if data is None:
        raise not_found("File not found.")
    return Response(content=data, media_type=f.content_type, headers={"Cache-Control": "private, no-store", "Content-Disposition": f'inline; filename="{f.original_name or "file"}"'})
