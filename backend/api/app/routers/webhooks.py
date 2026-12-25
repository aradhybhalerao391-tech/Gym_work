"""Provider webhooks: Razorpay payment events and WhatsApp delivery status callbacks."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from rg_db.models import EmergencyAlertDelivery
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..errors import AppError, bad_request
from ..services import billing

log = logging.getLogger("royal_gym.webhooks")

router = APIRouter(tags=["webhooks"])


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    raw = await request.body()
    signature = request.headers.get("x-razorpay-signature", "")
    event_id = request.headers.get("x-razorpay-event-id")
    return billing.process_razorpay_webhook(db, raw, signature, event_id)


@router.get("/webhooks/whatsapp")
def whatsapp_verify(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> Response:
    settings = get_settings()
    if hub_mode != "subscribe":
        raise bad_request("INVALID_HANDSHAKE", "Unsupported verification mode.")
    if not settings.whatsapp_verify_token or not hub_verify_token or not hmac.compare_digest(hub_verify_token, settings.whatsapp_verify_token):
        raise AppError(403, "VERIFY_TOKEN_INVALID", "Verification token does not match.")
    return Response(content=hub_challenge or "", media_type="text/plain")


@router.post("/webhooks/whatsapp")
async def whatsapp_receive(request: Request, db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    if not settings.whatsapp_app_secret:
        # Without the Meta app secret we cannot authenticate the callback, so we
        # refuse instead of trusting unverified status payloads.
        raise AppError(503, "WEBHOOK_NOT_CONFIGURED", "WhatsApp webhook secret is not configured.")
    raw = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(settings.whatsapp_app_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature or ""):
        raise AppError(401, "WEBHOOK_SIGNATURE_INVALID", "Invalid webhook signature.")
    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise bad_request("INVALID_PAYLOAD", "Webhook body is not valid JSON.") from exc

    updated = 0
    for entry in body.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for st in value.get("statuses") or []:
                ref = st.get("id")
                status = (st.get("status") or "").lower()
                if not ref:
                    continue
                delivery = db.scalar(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.provider_ref == ref).with_for_update())
                if delivery is None or delivery.channel != "WHATSAPP":
                    continue
                if status == "failed":
                    errors = st.get("errors") or []
                    delivery.status = "FAILED"
                    delivery.error = ((errors[0].get("title") or errors[0].get("message") or "WhatsApp reported failure") if errors else "WhatsApp reported failure")[:500]
                elif status in ("delivered", "read"):
                    delivery.status = "DELIVERED"
                    delivery.error = None
                elif status == "sent" and delivery.status in ("PENDING", "FAILED"):
                    delivery.status = "SENT"
                else:
                    continue
                updated += 1
    log.info("WhatsApp webhook processed, %s delivery updates", updated)
    return {"status": "ok", "updated": updated}
