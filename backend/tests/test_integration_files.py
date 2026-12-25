"""Integration tests for file uploads, EXIF stripping, private serving, sharing gates, and receipts (FILE-01..08)."""

from __future__ import annotations

import io
import uuid
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from helpers import (
    API,
    assert_error,
    audit_actions,
    count,
    make_file,
    make_owner,
    make_payment,
    mdelete,
    member_login,
    mget,
    mpatch,
    mpost,
    oget,
    opost,
    owner_login,
)

pytestmark = pytest.mark.integration


def _png_bytes() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, "PNG")
    return buf.getvalue()


def _jpeg_with_exif() -> bytes:
    from PIL import Image

    exif = Image.Exif()
    exif[0x010E] = "Secret Location 28.6139N 77.2090E"
    exif[0x013B] = "Private Photographer"
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), (120, 40, 200)).save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def _member_obj(db, payload: dict):
    from rg_db.models import User

    return db.get(User, uuid.UUID(payload["id"]))


def _owner_client(client_factory, db, *, role: str = "SUPER_ADMIN"):
    owner, secret = make_owner(db, role=role)
    oc = client_factory()
    owner_login(oc, owner, secret)
    return oc, owner, secret


def _post(client: TestClient, path: str, **kw):
    return opost(client, path, **kw) if client.cookies.get("rg_owner_csrf") else mpost(client, path, **kw)


def _intent(client: TestClient, *, purpose: str, filename: str, content_type: str, size_bytes: int):
    return _post(
        client,
        f"{API}/files/upload-intents",
        json={"purpose": purpose, "filename": filename, "content_type": content_type, "size_bytes": size_bytes},
    )


def _upload_complete(client: TestClient, file_id: str, data: bytes, content_type: str):
    upload = _post(client, f"{API}/files/{file_id}/content", content=data, headers={"Content-Type": content_type})
    assert upload.status_code == 200, upload.text
    return _post(client, f"{API}/files/{file_id}/complete")


def _fetch(client: TestClient, url: str):
    parsed = urlparse(url)
    return client.get(f"{parsed.path}?{parsed.query}")


def test_file01_upload_intent_rejects_bad_mime_oversize_and_role_purpose(client: TestClient, client_factory, db, settings) -> None:
    from rg_db.models import FileObject

    # Unauthenticated intent is rejected.
    anon = client.post(
        f"{API}/files/upload-intents",
        json={"purpose": "PROGRESS_PHOTO", "filename": "a.png", "content_type": "image/png", "size_bytes": 10},
    )
    assert_error(anon, 401, "UNAUTHENTICATED")

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)

    wrong_role = _intent(client, purpose="PRODUCT_IMAGE", filename="p.png", content_type="image/png", size_bytes=100)
    assert_error(wrong_role, 403, "PURPOSE_NOT_ALLOWED")

    bad_mime = _intent(client, purpose="PROGRESS_PHOTO", filename="a.pdf", content_type="application/pdf", size_bytes=100)
    assert_error(bad_mime, 422, "UNSUPPORTED_FILE_TYPE")

    bad_report_mime = _intent(client, purpose="REPORT_ATTACHMENT", filename="a.exe", content_type="application/x-msdownload", size_bytes=100)
    assert_error(bad_report_mime, 422, "UNSUPPORTED_FILE_TYPE")

    oversize = _intent(client, purpose="PROGRESS_PHOTO", filename="big.png", content_type="image/png", size_bytes=5 * 1024 * 1024 + 1)
    assert_error(oversize, 422, "FILE_TOO_LARGE")

    zero = _intent(client, purpose="PROGRESS_PHOTO", filename="zero.png", content_type="image/png", size_bytes=0)
    assert_error(zero, 422, "VALIDATION_ERROR")

    # Valid member private intent.
    private_intent = _intent(client, purpose="PROGRESS_PHOTO", filename="front.png", content_type="image/png", size_bytes=123)
    assert private_intent.status_code == 201, private_intent.text
    pi = private_intent.json()
    assert pi["purpose"] == "PROGRESS_PHOTO"
    assert pi["method"] == "POST"
    assert pi["upload_url"].endswith(f"/api/v1/files/{pi['file_id']}/content")
    assert pi["headers"] == {"Content-Type": "image/png"}
    assert pi["max_bytes"] == 5 * 1024 * 1024
    db.expire_all()
    row = db.get(FileObject, uuid.UUID(pi["file_id"]))
    assert row.status == "PENDING"
    assert row.is_public is False
    assert row.bucket == settings.storage_private_bucket
    assert row.owner_user_id == member.id

    # Valid member public intent (profile photo) goes to the public bucket.
    public_intent = _intent(client, purpose="MEMBER_PHOTO", filename="me.png", content_type="image/png", size_bytes=len(_png_bytes()))
    assert public_intent.status_code == 201
    db.expire_all()
    pub_row = db.get(FileObject, uuid.UUID(public_intent.json()["file_id"]))
    assert pub_row.is_public is True
    assert pub_row.bucket == settings.storage_public_bucket

    # Owner purposes and limits.
    oc, _, _ = _owner_client(client_factory, db)
    owner_wrong = _intent(oc, purpose="PROGRESS_PHOTO", filename="p.png", content_type="image/png", size_bytes=100)
    assert_error(owner_wrong, 403, "PURPOSE_NOT_ALLOWED")
    owner_bad_mime = _intent(oc, purpose="PRODUCT_MODEL", filename="m.glb", content_type="application/pdf", size_bytes=100)
    assert_error(owner_bad_mime, 422, "UNSUPPORTED_FILE_TYPE")
    owner_oversize = _intent(oc, purpose="PRODUCT_MODEL", filename="m.glb", content_type="model/gltf-binary", size_bytes=25 * 1024 * 1024 + 1)
    assert_error(owner_oversize, 422, "FILE_TOO_LARGE")
    model_intent = _intent(oc, purpose="PRODUCT_MODEL", filename="tee.glb", content_type="model/gltf-binary", size_bytes=1024)
    assert model_intent.status_code == 201, model_intent.text
    assert model_intent.json()["max_bytes"] == 25 * 1024 * 1024
    db.expire_all()
    model_row = db.get(FileObject, uuid.UUID(model_intent.json()["file_id"]))
    assert model_row.is_public is True
    export_intent = _intent(oc, purpose="EXPORT", filename="report.pdf", content_type="application/pdf", size_bytes=1024)
    assert export_intent.status_code == 201, export_intent.text
    db.expire_all()
    export_row = db.get(FileObject, uuid.UUID(export_intent.json()["file_id"]))
    assert export_row.is_public is False
    assert export_row.bucket != model_row.bucket


def test_file02_completion_validates_upload_size_and_strips_exif(client: TestClient, client_factory, db, settings) -> None:
    from app import providers
    from PIL import Image
    from rg_db.models import FileObject

    member_login(client)

    # Missing object cannot be completed.
    missing = _intent(client, purpose="PROGRESS_PHOTO", filename="front.jpg", content_type="image/jpeg", size_bytes=500)
    assert missing.status_code == 201
    missing_id = missing.json()["file_id"]
    complete_missing = _post(client, f"{API}/files/{missing_id}/complete")
    assert_error(complete_missing, 422, "UPLOAD_MISSING")

    # Mismatched content type and empty uploads are rejected.
    mismatch = _post(
        client,
        f"{API}/files/{missing_id}/content",
        content=_png_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert_error(mismatch, 422, "CONTENT_TYPE_MISMATCH")
    empty = _post(client, f"{API}/files/{missing_id}/content", content=b"", headers={"Content-Type": "image/jpeg"})
    assert_error(empty, 422, "EMPTY_FILE")

    # Oversize body is rejected at upload time.
    big = _post(
        client,
        f"{API}/files/{missing_id}/content",
        content=b"\x00" * (5 * 1024 * 1024 + 1),
        headers={"Content-Type": "image/jpeg"},
    )
    assert_error(big, 422, "FILE_TOO_LARGE")

    # Abort marks the upload deleted.
    aborted = _post(client, f"{API}/files/{missing_id}/abort")
    assert aborted.status_code == 204
    db.expire_all()
    assert db.get(FileObject, uuid.UUID(missing_id)).status == "DELETED"

    # Real JPEG with EXIF is re-encoded and EXIF is stripped.
    raw = _jpeg_with_exif()
    assert b"Exif" in raw
    intent = _intent(client, purpose="PROGRESS_PHOTO", filename="side.jpg", content_type="image/jpeg", size_bytes=99999)
    assert intent.status_code == 201
    file_id = intent.json()["file_id"]
    upload = _post(client, f"{API}/files/{file_id}/content", content=raw, headers={"Content-Type": "image/jpeg"})
    assert upload.status_code == 200, upload.text
    assert upload.json() == {"received": len(raw), "file_id": file_id}

    completed = _post(client, f"{API}/files/{file_id}/complete")
    assert completed.status_code == 200, completed.text
    body = completed.json()
    assert body["status"] == "READY"
    assert body["content_type"] == "image/jpeg"
    assert body["upload_url"] is None
    assert body["size_bytes"] != len(raw)
    assert body["size_bytes"] < len(raw)

    db.expire_all()
    row = db.get(FileObject, uuid.UUID(file_id))
    assert row.status == "READY"
    assert row.size_bytes == body["size_bytes"]
    stored = providers.storage_read(settings, row.bucket, row.object_key)
    assert stored is not None
    assert stored != raw
    assert b"Secret Location" not in stored
    assert b"Private Photographer" not in stored
    with Image.open(io.BytesIO(stored)) as img:
        assert img.size == (24, 24)
        exif = img.getexif()
        assert 0x010E not in exif
        assert 0x013B not in exif

    # Completion is idempotent and further content upload is rejected.
    again = _post(client, f"{API}/files/{file_id}/complete")
    assert again.status_code == 200
    assert again.json()["id"] == file_id
    reupload = _post(client, f"{API}/files/{file_id}/content", content=raw, headers={"Content-Type": "image/jpeg"})
    assert_error(reupload, 409, "FILE_ALREADY_COMPLETED")

    # Invalid image is rejected and removed from storage.
    bad_image_intent = _intent(client, purpose="PROGRESS_PHOTO", filename="bad.png", content_type="image/png", size_bytes=20)
    bad_id = bad_image_intent.json()["file_id"]
    upload_bad = _post(client, f"{API}/files/{bad_id}/content", content=b"not-a-real-png", headers={"Content-Type": "image/png"})
    assert upload_bad.status_code == 200
    bad_complete = _post(client, f"{API}/files/{bad_id}/complete")
    assert_error(bad_complete, 422, "INVALID_IMAGE")
    db.expire_all()
    bad_row = db.get(FileObject, uuid.UUID(bad_id))
    assert bad_row.status == "PENDING"
    assert providers.storage_exists(settings, bad_row.bucket, bad_row.object_key) is False

    # Public member photo serves anonymously with safe headers.
    pub_intent = _intent(client, purpose="MEMBER_PHOTO", filename="me.png", content_type="image/png", size_bytes=len(_png_bytes()))
    pub_id = pub_intent.json()["file_id"]
    pub_done = _upload_complete(client, pub_id, _png_bytes(), "image/png")
    assert pub_done.status_code == 200, pub_done.text
    assert pub_done.json()["is_public"] is True
    assert pub_done.json()["public_url"]
    anon = client_factory()
    public_resp = _fetch(anon, pub_done.json()["public_url"])
    assert public_resp.status_code == 200
    assert public_resp.content.startswith(b"\x89PNG")
    with Image.open(io.BytesIO(public_resp.content)) as served:
        assert served.size == (8, 8)
    assert "public" in public_resp.headers["cache-control"]
    assert public_resp.headers["x-content-type-options"] == "nosniff"

    # Owner model and PDF validation.
    oc, _, _ = _owner_client(client_factory, db)
    model_intent = _intent(oc, purpose="PRODUCT_MODEL", filename="tee.glb", content_type="model/gltf-binary", size_bytes=100)
    model_id = model_intent.json()["file_id"]
    upload_model = _post(oc, f"{API}/files/{model_id}/content", content=b"not-a-model", headers={"Content-Type": "model/gltf-binary"})
    assert upload_model.status_code == 200
    bad_model = _post(oc, f"{API}/files/{model_id}/complete")
    assert_error(bad_model, 422, "INVALID_MODEL")

    model2 = _intent(oc, purpose="PRODUCT_MODEL", filename="tee.glb", content_type="model/gltf-binary", size_bytes=100)
    model2_id = model2.json()["file_id"]
    glb = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 32
    ok_model = _upload_complete(oc, model2_id, glb, "model/gltf-binary")
    assert ok_model.status_code == 200, ok_model.text
    assert ok_model.json()["status"] == "READY"
    assert ok_model.json()["content_type"] == "model/gltf-binary"

    pdf_intent = _intent(oc, purpose="EXPORT", filename="out.pdf", content_type="application/pdf", size_bytes=100)
    pdf_id = pdf_intent.json()["file_id"]
    _post(oc, f"{API}/files/{pdf_id}/content", content=b"not-a-pdf", headers={"Content-Type": "application/pdf"})
    bad_pdf = _post(oc, f"{API}/files/{pdf_id}/complete")
    assert_error(bad_pdf, 422, "INVALID_PDF")

    pdf2 = _intent(oc, purpose="EXPORT", filename="out.pdf", content_type="application/pdf", size_bytes=100)
    ok_pdf = _upload_complete(oc, pdf2.json()["file_id"], b"%PDF-1.4\n%test\n", "application/pdf")
    assert ok_pdf.status_code == 200, ok_pdf.text
    assert ok_pdf.json()["content_type"] == "application/pdf"

    # Member cannot complete an owner's file (404).
    foreign = _post(client, f"{API}/files/{pdf2.json()['file_id']}/complete")
    assert_error(foreign, 404, "NOT_FOUND")


def test_file03_private_file_requires_authorization_and_ownership(client: TestClient, client_factory, db, settings) -> None:
    from app import providers

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    data = _png_bytes()
    private_file = make_file(db, owner=member, purpose="PROGRESS_PHOTO", content_type="image/png", data=data, is_public=False)
    signed = providers.sign_private_file(settings, str(private_file.id), str(member.id))
    parsed = urlparse(signed)

    anon = client_factory()
    assert_error(anon.get(f"{parsed.path}?{parsed.query}"), 401, "UNAUTHENTICATED")

    unsigned = client.get(f"{API}/files/private/{private_file.id}")
    assert unsigned.status_code == 422

    tampered = client.get(f"{parsed.path}?uid={member.id}&exp=9999999999&sig=deadbeef")
    assert_error(tampered, 403, "FILE_LINK_INVALID")

    ok = client.get(f"{parsed.path}?{parsed.query}")
    assert ok.status_code == 200
    assert ok.content == data
    assert ok.headers["cache-control"] == "private, no-store"
    assert ok.headers["content-type"].startswith("image/png")

    # Private object keys are not exposed through the public route.
    assert client.get(f"{API}/files/public/{private_file.object_key}").status_code == 404

    # The signed URL is bound to the member it was issued for.
    oc, _, _ = _owner_client(client_factory, db)
    assert_error(oc.get(f"{parsed.path}?{parsed.query}"), 401, "UNAUTHENTICATED")

    # Only the owner of the file can mint a signed URL.
    assert anon.get(f"{API}/files/{private_file.id}/url").status_code == 401
    mine = mget(client, f"{API}/files/{private_file.id}/url")
    assert mine.status_code == 200, mine.text
    assert mine.json()["expires_in"] == settings.storage_signed_url_ttl_seconds
    assert client_factory().get(f"{API}/files/{private_file.id}/url").status_code == 401

    other = client_factory()
    member_login(other)
    assert_error(mget(other, f"{API}/files/{private_file.id}/url"), 404, "NOT_FOUND")
    assert_error(oget(oc, f"{API}/files/{private_file.id}/url"), 404, "NOT_FOUND")

    # A public file is anonymously readable.
    public_file = make_file(db, owner=member, purpose="MEMBER_PHOTO", content_type="image/png", data=data, is_public=True)
    public_url = providers.public_file_url(settings, public_file.object_key)
    pub = anon.get(urlparse(public_url).path)
    assert pub.status_code == 200
    assert pub.content == data


def test_file04_signed_url_expires_after_ttl(client: TestClient, db, settings) -> None:
    from app import providers

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    f = make_file(db, owner=member, purpose="PROGRESS_PHOTO", content_type="image/png", data=_png_bytes(), is_public=False)

    valid = providers.sign_private_file(settings, str(f.id), str(member.id))
    parsed = urlparse(valid)
    resp = client.get(f"{parsed.path}?{parsed.query}")
    assert resp.status_code == 200

    expired = providers.sign_private_file(settings, str(f.id), str(member.id), ttl_seconds=-5)
    exp_parsed = urlparse(expired)
    assert_error(client.get(f"{exp_parsed.path}?{exp_parsed.query}"), 403, "FILE_LINK_INVALID")

    # A URL signed for a different file id or user is rejected.
    wrong_user = providers.sign_private_file(settings, str(f.id), str(uuid.uuid4()))
    wu = urlparse(wrong_user)
    assert_error(client.get(f"{wu.path}?{wu.query}"), 401, "UNAUTHENTICATED")

    # The API reports the configured TTL and an expiry timestamp.
    other_file = make_file(db, owner=member, purpose="PROGRESS_PHOTO", content_type="image/png", data=_png_bytes(), is_public=False)
    photo = mpost(client, f"{API}/me/progress/photos", json={"file_id": str(other_file.id), "pose": "FRONT"})
    assert photo.status_code == 201, photo.text
    photo_id = photo.json()["id"]
    url_resp = mget(client, f"{API}/me/progress/photos/{photo_id}/url")
    assert url_resp.status_code == 200
    assert url_resp.json()["expires_in"] == settings.storage_signed_url_ttl_seconds
    assert url_resp.json()["expires_at"]
    fetched = _fetch(client, url_resp.json()["url"])
    assert fetched.status_code == 200


def test_file05_member_cannot_access_another_members_progress_or_report_attachment(client: TestClient, client_factory, db) -> None:
    b_client = client_factory()
    b_payload = member_login(b_client)
    b_user = _member_obj(db, b_payload)
    photo_file = make_file(db, owner=b_user, purpose="PROGRESS_PHOTO", content_type="image/png", data=_png_bytes(), is_public=False)
    photo_resp = mpost(b_client, f"{API}/me/progress/photos", json={"file_id": str(photo_file.id), "pose": "FRONT"})
    assert photo_resp.status_code == 201, photo_resp.text
    photo_id = photo_resp.json()["id"]
    photo_url = photo_resp.json()["url"]

    attachment = make_file(db, owner=b_user, purpose="REPORT_ATTACHMENT", content_type="image/png", data=_png_bytes(), is_public=False)
    report_resp = mpost(
        b_client,
        f"{API}/me/reports",
        json={
            "category": "EQUIPMENT",
            "subject": "Broken bench",
            "description": "The bench press pad is torn near the rack.",
            "attachment_file_id": str(attachment.id),
        },
    )
    assert report_resp.status_code == 201, report_resp.text
    report_id = report_resp.json()["id"]
    b_detail = mget(b_client, f"{API}/me/reports/{report_id}")
    assert b_detail.status_code == 200
    assert b_detail.json()["attachment_url"]
    b_attachment_url = b_detail.json()["attachment_url"]

    # Member A signs in and attempts to reach B's data.
    member_login(client)
    assert_error(_fetch(client, photo_url), 401, "UNAUTHENTICATED")
    assert_error(_fetch(client, b_attachment_url), 401, "UNAUTHENTICATED")
    assert_error(mget(client, f"{API}/me/progress/photos/{photo_id}/url"), 404, "NOT_FOUND")
    assert_error(mdelete(client, f"{API}/me/progress/photos/{photo_id}"), 404, "NOT_FOUND")
    assert_error(mget(client, f"{API}/files/{photo_file.id}/url"), 404, "NOT_FOUND")
    assert_error(mget(client, f"{API}/me/reports/{report_id}"), 404, "NOT_FOUND")
    assert_error(mpost(client, f"{API}/me/reports/{report_id}/close", json={"reason": "nope"}), 404, "NOT_FOUND")
    assert mget(client, f"{API}/me/reports").json()["data"] == []
    assert mget(client, f"{API}/me/progress/photos").json()["data"] == []

    # Member A cannot attach B's file to their own report.
    a_report = mpost(
        client,
        f"{API}/me/reports",
        json={
            "category": "HYGIENE",
            "subject": "Locker room",
            "description": "The locker room floor is wet near the showers.",
            "attachment_file_id": str(attachment.id),
        },
    )
    assert_error(a_report, 422, "INVALID_ATTACHMENT")

    # Owner can view the report attachment via a signed URL and the access is audited.
    oc, owner, _ = _owner_client(client_factory, db)
    detail = oget(oc, f"{API}/owner/reports/{report_id}")
    assert detail.status_code == 200, detail.text
    owner_attachment_url = detail.json()["attachment_url"]
    assert owner_attachment_url
    fetched = _fetch(oc, owner_attachment_url)
    assert fetched.status_code == 200
    assert fetched.content == _png_bytes()
    audits = audit_actions(db, "report.attachment_accessed")
    assert len(audits) == 1
    assert audits[0].actor_user_id == owner.id
    assert audits[0].entity_id == str(report_id)
    assert audits[0].after["file_id"] == str(attachment.id)

    # Signed URLs are audience/owner bound.
    assert_error(_fetch(client, owner_attachment_url), 401, "UNAUTHENTICATED")
    assert_error(_fetch(oc, b_attachment_url), 401, "UNAUTHENTICATED")
    assert_error(oget(oc, f"{API}/files/{attachment.id}/url"), 404, "NOT_FOUND")
    assert _fetch(b_client, b_attachment_url).status_code == 200

    # Owner can also mint a member photo URL only for their own files.
    assert_error(oget(oc, f"{API}/files/{photo_file.id}/url"), 404, "NOT_FOUND")


def test_file06_file07_owner_progress_access_gated_by_sharing_and_always_audited(client: TestClient, client_factory, db, settings) -> None:
    from app.timeutil import ist_today

    b_client = client_factory()
    b_payload = member_login(b_client)
    b_user = _member_obj(db, b_payload)
    entry = mpost(
        b_client,
        f"{API}/me/progress",
        json={"entry_date": ist_today().isoformat(), "weight_kg": 72.5, "waist_cm": 82, "notes": "Week 1"},
    )
    assert entry.status_code == 201, entry.text
    photo_file = make_file(db, owner=b_user, purpose="PROGRESS_PHOTO", content_type="image/png", data=_png_bytes(), is_public=False)
    photo_resp = mpost(b_client, f"{API}/me/progress/photos", json={"file_id": str(photo_file.id), "pose": "SIDE"})
    assert photo_resp.status_code == 201, photo_resp.text
    photo_id = photo_resp.json()["id"]
    member_photo_url = photo_resp.json()["url"]

    oc, owner, _ = _owner_client(client_factory, db)
    progress_path = f"{API}/owner/members/{b_user.id}/progress"
    photo_url_path = f"{API}/owner/members/{b_user.id}/progress/photos/{photo_id}/url"

    # Default PRIVATE: denied, denial audited.
    denied = oget(oc, progress_path)
    assert_error(denied, 403, "PROGRESS_PRIVATE")
    assert_error(oget(oc, photo_url_path), 403, "PHOTOS_NOT_SHARED")
    assert len(audit_actions(db, "member.progress_access_denied")) == 1
    from rg_db.models import AuditLog

    assert count(db, AuditLog, AuditLog.action == "member.progress_viewed") == 0

    # SUMMARY: entries visible, photos hidden.
    pref = mpatch(b_client, f"{API}/me/profile/preferences", json={"progress_sharing": "SUMMARY"})
    assert pref.status_code == 200, pref.text
    assert pref.json()["progress_sharing"] == "SUMMARY"
    summary = oget(oc, progress_path)
    assert summary.status_code == 200, summary.text
    s_body = summary.json()
    assert s_body["progress_sharing"] == "SUMMARY"
    assert len(s_body["data"]) == 1
    assert s_body["data"][0]["weight_kg"] == "72.50"
    assert s_body["photos"] == []
    assert_error(oget(oc, photo_url_path), 403, "PHOTOS_NOT_SHARED")

    # PHOTOS: entries and photos visible with owner-bound signed URLs.
    pref2 = mpatch(b_client, f"{API}/me/profile/preferences", json={"progress_sharing": "PHOTOS"})
    assert pref2.status_code == 200
    assert pref2.json()["progress_sharing"] == "PHOTOS"
    with_photos = oget(oc, progress_path)
    assert with_photos.status_code == 200, with_photos.text
    p_body = with_photos.json()
    assert p_body["progress_sharing"] == "PHOTOS"
    assert len(p_body["data"]) == 1
    assert len(p_body["photos"]) == 1
    listed_photo = p_body["photos"][0]
    assert listed_photo["id"] == photo_id
    assert listed_photo["pose"] == "SIDE"
    assert listed_photo["expires_in"] == settings.storage_signed_url_ttl_seconds
    assert _fetch(oc, listed_photo["url"]).status_code == 200

    url_resp = oget(oc, photo_url_path)
    assert url_resp.status_code == 200, url_resp.text
    assert url_resp.json()["expires_in"] == settings.storage_signed_url_ttl_seconds
    owner_url = url_resp.json()["url"]
    fetched = _fetch(oc, owner_url)
    assert fetched.status_code == 200
    assert fetched.content == _png_bytes()

    # Signed URLs are bound to the user they were issued for.
    assert_error(_fetch(b_client, owner_url), 401, "UNAUTHENTICATED")
    assert_error(_fetch(oc, member_photo_url), 401, "UNAUTHENTICATED")
    assert _fetch(b_client, member_photo_url).status_code == 200

    # Every owner progress access has an audit row with actor and context.
    viewed = audit_actions(db, "member.progress_viewed")
    assert len(viewed) == 2  # SUMMARY + PHOTOS
    assert all(a.actor_user_id == owner.id for a in viewed)
    assert all(a.entity_type == "user" and a.entity_id == str(b_user.id) for a in viewed)
    assert viewed[0].after["progress_sharing"] == "SUMMARY"
    assert viewed[0].after["photos"] == 0
    assert viewed[1].after["progress_sharing"] == "PHOTOS"
    assert viewed[1].after["photos"] == 1

    photo_audits = audit_actions(db, "member.progress_photo_accessed")
    assert len(photo_audits) == 1
    assert photo_audits[0].actor_user_id == owner.id
    assert photo_audits[0].entity_type == "member_progress_photo"
    assert photo_audits[0].entity_id == photo_id
    assert photo_audits[0].after["member_user_id"] == str(b_user.id)

    denied_audits = audit_actions(db, "member.progress_access_denied")
    assert len(denied_audits) == 1
    assert denied_audits[0].actor_user_id == owner.id
    assert denied_audits[0].after["progress_sharing"] == "PRIVATE"

    # Member sharing changes are audited with before/after.
    changes = audit_actions(db, "member.progress_sharing_changed")
    assert len(changes) == 2
    assert changes[0].before == {"progress_sharing": "PRIVATE"}
    assert changes[0].after == {"progress_sharing": "SUMMARY"}
    assert changes[1].before == {"progress_sharing": "SUMMARY"}
    assert changes[1].after == {"progress_sharing": "PHOTOS"}


def test_file08_receipt_url_only_for_payment_owner_and_authorized_owner(client: TestClient, client_factory, db, settings) -> None:
    from app import providers

    member_payload = member_login(client)
    member = _member_obj(db, member_payload)
    captured = make_payment(db, member, amount=700)
    pending = make_payment(db, member, status="PENDING", provider="RAZORPAY")

    # Pending payments never get a receipt.
    assert_error(mget(client, f"{API}/me/payments/{pending.id}/receipt"), 409, "RECEIPT_UNAVAILABLE")

    member_receipt = mget(client, f"{API}/me/payments/{captured.id}/receipt")
    assert member_receipt.status_code == 200, member_receipt.text
    member_url = member_receipt.json()["url"]
    assert member_receipt.json()["expires_in"] == settings.storage_signed_url_ttl_seconds
    member_fetch = _fetch(client, member_url)
    assert member_fetch.status_code == 200
    assert member_fetch.content.startswith(b"%PDF-")

    # Another member cannot obtain or use the receipt URL.
    other = client_factory()
    member_login(other)
    assert_error(mget(other, f"{API}/me/payments/{captured.id}/receipt"), 404, "NOT_FOUND")
    assert_error(_fetch(other, member_url), 401, "UNAUTHENTICATED")
    assert_error(client_factory().get(f"{API}/files/private/{member_receipt.json()['file_id']}?uid={member.id}&exp=9999999999&sig=bad"), 403, "FILE_LINK_INVALID")

    # Member sessions cannot reach owner receipt routes.
    assert_error(other.get(f"{API}/owner/payments/{captured.id}/receipt", headers={"Origin": "http://localhost:3001"}), 403, "FORBIDDEN")

    # Authorized owner (including role OWNER) can mint a receipt URL bound to them.
    oc, owner, _ = _owner_client(client_factory, db, role="OWNER")
    owner_pending = oget(oc, f"{API}/owner/payments/{pending.id}/receipt")
    assert_error(owner_pending, 409, "RECEIPT_UNAVAILABLE")
    owner_missing = oget(oc, f"{API}/owner/payments/{uuid.uuid4()}/receipt")
    assert_error(owner_missing, 404, "NOT_FOUND")

    owner_receipt = oget(oc, f"{API}/owner/payments/{captured.id}/receipt")
    assert owner_receipt.status_code == 200, owner_receipt.text
    owner_body = owner_receipt.json()
    assert owner_body["file_id"] == member_receipt.json()["file_id"]
    assert owner_body["content_type"] == "application/pdf"
    assert owner_body["expires_in"] == settings.storage_signed_url_ttl_seconds
    owner_fetch = _fetch(oc, owner_body["url"])
    assert owner_fetch.status_code == 200
    assert owner_fetch.content.startswith(b"%PDF-")
    audits = audit_actions(db, "payment.receipt_accessed")
    assert len(audits) == 1
    assert audits[0].actor_user_id == owner.id
    assert audits[0].entity_type == "payment"
    assert audits[0].entity_id == str(captured.id)
    assert audits[0].after["member_user_id"] == str(member.id)

    # URLs are bound to the signed-in recipient; expired URLs are rejected.
    assert_error(_fetch(client, owner_body["url"]), 401, "UNAUTHENTICATED")
    assert_error(_fetch(oc, member_url), 401, "UNAUTHENTICATED")
    assert_error(client_factory().get(urlparse(member_url).path + "?" + urlparse(member_url).query), 401, "UNAUTHENTICATED")
    expired = providers.sign_private_file(settings, owner_body["file_id"], str(owner.id), ttl_seconds=-5)
    assert_error(_fetch(oc, expired), 403, "FILE_LINK_INVALID")
