"""Deterministic PDF receipts for captured payments (ReportLab)."""

from __future__ import annotations

import io
import uuid

from reportlab.lib.pagesizes import A5
from reportlab.pdfgen import canvas
from rg_db.models import FileObject, Payment, User
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import providers
from ..config import get_settings
from ..errors import conflict
from ..timeutil import format_ist, utcnow


def _draw_receipt(payment: Payment, member: User) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5)
    w, h = A5
    c.setFillColorRGB(0.063, 0.067, 0.075)
    c.rect(0, h - 70, w, 70, fill=1, stroke=0)
    c.setFillColorRGB(0.839, 0.71, 0.427)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(30, h - 44, "ROYAL GYM")
    c.setFont("Helvetica", 9)
    c.drawRightString(w - 30, h - 42, "PAYMENT RECEIPT")
    c.setFillColorRGB(0.1, 0.1, 0.1)
    y = h - 105
    c.setFont("Helvetica-Bold", 12)
    c.drawString(30, y, f"Receipt: RG-{str(payment.id)[:8].upper()}")
    y -= 22
    rows = [
        ("Member", member.full_name),
        ("Phone", member.phone or "—"),
        ("Purpose", payment.purpose.title()),
        ("Plan", f"{payment.plan_name or '—'} ({payment.plan_duration_days or '—'} days)" if payment.purpose == "MEMBERSHIP" else "Merchandise"),
        ("Amount", f"INR {payment.amount:.2f}"),
        ("Method", f"{payment.provider}" + (f" / {payment.method}" if payment.method else "")),
        ("Status", payment.status + (" (SIMULATED - DEV)" if payment.simulated else "")),
        ("Captured", format_ist(payment.captured_at) or "—"),
        ("Payment ID", str(payment.id)),
        ("Provider ref", payment.provider_payment_id or payment.provider_order_id or "—"),
    ]
    c.setFont("Helvetica", 10)
    for label, value in rows:
        c.setFont("Helvetica", 9)
        c.setFillColorRGB(0.4, 0.4, 0.4)
        c.drawString(30, y, label.upper())
        c.setFont("Helvetica", 11)
        c.setFillColorRGB(0.08, 0.08, 0.08)
        c.drawString(140, y, str(value)[:70])
        y -= 22
    y -= 8
    c.setStrokeColorRGB(0.84, 0.71, 0.43)
    c.line(30, y, w - 30, y)
    y -= 18
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    note = "Simulated payment for development. No money was collected." if payment.simulated else "Computer-generated receipt. Retain for your records."
    c.drawString(30, y, note)
    c.drawString(30, 26, f"Generated {format_ist(utcnow())}")
    c.showPage()
    c.save()
    return buf.getvalue()


def get_or_create_receipt(db: Session, payment: Payment, member: User, *, signer_user_id: uuid.UUID | None = None) -> tuple[FileObject, str]:
    settings = get_settings()
    if payment.status not in ("CAPTURED", "REFUNDED", "PARTIALLY_REFUNDED") or payment.purpose != "MEMBERSHIP":
        raise conflict("RECEIPT_UNAVAILABLE", "Receipts are available only for captured membership payments.")
    key = f"receipts/{payment.id}.pdf"
    existing = db.scalar(select(FileObject).where(FileObject.object_key == key))
    if existing is None or not providers.storage_exists(settings, settings.storage_private_bucket, key):
        pdf = _draw_receipt(payment, member)
        providers.storage_put(settings, settings.storage_private_bucket, key, pdf, "application/pdf")
        if existing is None:
            existing = FileObject(
                owner_user_id=member.id,
                purpose="RECEIPT",
                bucket=settings.storage_private_bucket,
                object_key=key,
                original_name=f"royal-gym-receipt-{str(payment.id)[:8]}.pdf",
                content_type="application/pdf",
                size_bytes=len(pdf),
                status="READY",
                is_public=False,
            )
            db.add(existing)
            db.flush()
        else:
            existing.size_bytes = len(pdf)
    url = providers.sign_private_file(settings, str(existing.id), str(signer_user_id or member.id))
    return existing, url
