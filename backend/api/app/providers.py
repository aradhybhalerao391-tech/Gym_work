"""Provider adapters: SMS OTP, Razorpay, local/S3-compatible storage, FCM push, WhatsApp.

Every adapter is explicit about what is real and what is simulated:
- `SMS_PROVIDER=dev` sends nothing; OTP values are never logged.
- Razorpay uses real HTTP when key id/secret are configured; otherwise development
  uses the in-app SIMULATOR (payments marked provider=SIMULATOR, simulated=True).
- Storage defaults to the local filesystem (`.local/storage`) with signed URLs.
- Push/WhatsApp fall back to a clearly-labelled development adapter that records
  the delivery as SENT but transmits nothing outside the server.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import mimetypes
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import Settings
from .errors import service_unavailable
from .resilience import CircuitOpenError, fcm_breaker, razorpay_breaker, sms_breaker, whatsapp_breaker
from .security import hmac_sha256_hex

log = logging.getLogger("royal_gym.providers")


# ---------------------------------------------------------------------------
# SMS / OTP
# ---------------------------------------------------------------------------


def sms_is_dev(settings: Settings) -> bool:
    return settings.sms_provider == "dev" or not settings.sms_provider


def send_sms_otp(settings: Settings, phone: str, code: str) -> None:
    if settings.is_test and not sms_is_dev(settings):
        raise RuntimeError("Live SMS provider blocked in test mode")
    if sms_is_dev(settings):
        return
    try:
        sms_breaker.before_call()
        if settings.sms_provider == "msg91" and settings.msg91_auth_key:
            resp = httpx.post(
                "https://control.msg91.com/api/v5/flow/",
                headers={"authkey": settings.msg91_auth_key, "Content-Type": "application/json"},
                json={
                    "template_id": settings.msg91_template_id,
                    "sender": settings.msg91_sender_id,
                    "recipients": [{"mobiles": phone.lstrip("+"), "otp": code}],
                },
                timeout=10.0,
            )
            resp.raise_for_status()
            sms_breaker.record_success()
            return
        if settings.sms_provider == "twilio" and settings.twilio_account_sid and settings.twilio_verify_service_sid:
            resp = httpx.post(
                f"https://verify.twilio.com/v2/Services/{settings.twilio_verify_service_sid}/Verifications",
                auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                data={"To": phone, "Channel": "sms"},
                timeout=10.0,
            )
            resp.raise_for_status()
            sms_breaker.record_success()
            return
        raise service_unavailable("PROVIDER_UNAVAILABLE", "SMS provider is not configured.")
    except CircuitOpenError as exc:
        log.warning("SMS circuit open: %s", exc)
        raise service_unavailable("PROVIDER_UNAVAILABLE", "SMS delivery is temporarily paused. Please try again shortly.") from exc
    except httpx.HTTPError as exc:
        sms_breaker.record_failure(type(exc).__name__)
        log.warning("SMS provider error: %s", exc)
        raise service_unavailable("PROVIDER_UNAVAILABLE", "We couldn't send the code right now. Try again shortly.") from exc


def sms_verify_code(settings: Settings, phone: str, code: str) -> bool | None:
    """For providers that verify server-side (Twilio Verify). None = verify locally against our hash."""
    if settings.sms_provider == "twilio" and settings.twilio_account_sid and settings.twilio_verify_service_sid:
        try:
            resp = httpx.post(
                f"https://verify.twilio.com/v2/Services/{settings.twilio_verify_service_sid}/VerificationCheck",
                auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                data={"To": phone, "Code": code},
                timeout=10.0,
            )
            return resp.status_code == 200 and resp.json().get("status") == "approved"
        except httpx.HTTPError:
            return False
    return None


# ---------------------------------------------------------------------------
# Storage (local filesystem implementation)
# ---------------------------------------------------------------------------


def _storage_root(settings: Settings) -> Path:
    root = Path(settings.local_storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def storage_put(settings: Settings, bucket: str, key: str, data: bytes, content_type: str | None = None) -> None:
    path = _storage_root(settings) / bucket / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def storage_read(settings: Settings, bucket: str, key: str) -> bytes | None:
    safe = Path(key)
    if safe.is_absolute() or ".." in safe.parts:
        return None
    path = _storage_root(settings) / bucket / safe
    if not path.is_file():
        return None
    return path.read_bytes()


def storage_exists(settings: Settings, bucket: str, key: str) -> bool:
    path = _storage_root(settings) / bucket / Path(key)
    return path.is_file()


def storage_delete(settings: Settings, bucket: str, key: str) -> None:
    path = _storage_root(settings) / bucket / Path(key)
    if path.is_file():
        path.unlink()


def storage_content_type(key: str) -> str:
    return mimetypes.guess_type(key)[0] or "application/octet-stream"


def public_file_url(settings: Settings, key: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/api/v1/files/public/{urllib.parse.quote(key)}"


def sign_private_file(settings: Settings, file_id: str, user_id: str, ttl_seconds: int | None = None) -> str:
    exp = int(time.time()) + int(ttl_seconds or settings.storage_signed_url_ttl_seconds)
    sig = hmac_sha256_hex(settings.session_secret, f"file:{file_id}:{user_id}:{exp}")
    q = urllib.parse.urlencode({"uid": user_id, "exp": exp, "sig": sig})
    return f"{settings.app_base_url.rstrip('/')}/api/v1/files/private/{file_id}?{q}"


def verify_private_file_signature(settings: Settings, file_id: str, user_id: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    expected = hmac_sha256_hex(settings.session_secret, f"file:{file_id}:{user_id}:{exp}")
    return hmac.compare_digest(expected, sig)


# ---------------------------------------------------------------------------
# Razorpay
# ---------------------------------------------------------------------------


def razorpay_configured(settings: Settings) -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret and not settings.is_test)


def payment_provider_for(settings: Settings) -> str:
    if razorpay_configured(settings):
        return "RAZORPAY"
    return "SIMULATOR"


class RazorpayError(Exception):
    def __init__(self, message: str, code: str = "PROVIDER_UNAVAILABLE") -> None:
        super().__init__(message)
        self.code = code


def _razorpay_request(settings: Settings, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    url = "https://api.razorpay.com/v1" + path
    try:
        razorpay_breaker.before_call()
    except CircuitOpenError as exc:
        raise RazorpayError("Payment gateway is temporarily unavailable. Please try again shortly.") from exc
    try:
        resp = httpx.request(
            method,
            url,
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            timeout=15.0,
            **kwargs,
        )
    except httpx.HTTPError as exc:
        razorpay_breaker.record_failure(type(exc).__name__)
        raise RazorpayError(f"Razorpay request failed: {exc}") from exc
    if resp.status_code >= 500:
        razorpay_breaker.record_failure(f"http_{resp.status_code}")
    else:
        razorpay_breaker.record_success()
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("error", {}).get("description", resp.text[:200])
        except Exception:
            detail = resp.text[:200]
        raise RazorpayError(f"Razorpay error ({resp.status_code}): {detail}")
    return resp.json()


def razorpay_create_order(settings: Settings, amount: str, receipt: str, notes: dict[str, str] | None = None) -> dict[str, Any]:
    paise = round(float(amount) * 100)
    return _razorpay_request(
        settings,
        "POST",
        "/orders",
        json={"amount": paise, "currency": "INR", "receipt": receipt, "notes": notes or {}, "payment_capture": 1},
    )


def razorpay_fetch_payment(settings: Settings, payment_id: str) -> dict[str, Any]:
    return _razorpay_request(settings, "GET", f"/payments/{urllib.parse.quote(payment_id)}")


def razorpay_fetch_order(settings: Settings, order_id: str) -> dict[str, Any]:
    return _razorpay_request(settings, "GET", f"/orders/{urllib.parse.quote(order_id)}")


def razorpay_create_refund(settings: Settings, payment_id: str, amount: str, notes: dict[str, str] | None = None) -> dict[str, Any]:
    paise = round(float(amount) * 100)
    return _razorpay_request(
        settings,
        "POST",
        f"/payments/{urllib.parse.quote(payment_id)}/refund",
        json={"amount": paise, "notes": notes or {}, "speed": "normal"},
    )


def razorpay_checkout_signature(settings: Settings, order_id: str, payment_id: str) -> str:
    return hmac_sha256_hex(settings.razorpay_key_secret, f"{order_id}|{payment_id}")


def razorpay_verify_webhook(settings: Settings, raw_body: bytes, signature: str) -> bool:
    if not settings.razorpay_webhook_secret:
        return False
    expected = hmac.new(settings.razorpay_webhook_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


# Simulator signatures (development only)
def simulator_signature(settings: Settings, order_id: str, payment_id: str) -> str:
    return hmac_sha256_hex(settings.session_secret, f"sim:{order_id}:{payment_id}")


# ---------------------------------------------------------------------------
# Push (FCM) and WhatsApp — with explicit development adapters
# ---------------------------------------------------------------------------


@dataclass
class DeliveryResult:
    ok: bool
    simulated: bool = False
    error: str | None = None
    provider_ref: str | None = None


def send_push(settings: Settings, token: str, title: str, body: str, data: dict[str, str] | None = None) -> DeliveryResult:
    if not settings.fcm_project_id or not settings.fcm_service_account_file:
        return DeliveryResult(ok=True, simulated=True, provider_ref="dev-push")
    if settings.is_test:
        raise RuntimeError("Live push provider blocked in test mode")
    try:
        fcm_breaker.before_call()
        result = _fcm_send(settings, token, title, body, data or {})
        if result.ok:
            fcm_breaker.record_success()
        else:
            fcm_breaker.record_failure(result.error)
        return result
    except CircuitOpenError as exc:
        return DeliveryResult(ok=False, error=str(exc)[:300])
    except Exception as exc:  # pragma: no cover - network path
        fcm_breaker.record_failure(type(exc).__name__)
        return DeliveryResult(ok=False, error=str(exc)[:300])


def _fcm_access_token(settings: Settings) -> str:  # pragma: no cover - requires real credentials
    import base64

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    info = json.loads(Path(settings.fcm_service_account_file).read_text(encoding="utf-8"))
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iss": info["client_email"],
        "scope": "https://www.googleapis.com/auth/firebase.messaging",
        "aud": info.get("token_uri", "https://oauth2.googleapis.com/token"),
        "iat": now,
        "exp": now + 3600,
    }
    signing_input = (
        base64.urlsafe_b64encode(json.dumps(header).encode()).rstrip(b"=")
        + b"."
        + base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    )
    private_key = serialization.load_pem_private_key(info["private_key"].encode(), password=None)
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    assertion = signing_input + b"." + base64.urlsafe_b64encode(signature).rstrip(b"=")
    resp = httpx.post(
        claims["aud"],
        data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion.decode()},
        timeout=10.0,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def _fcm_send(settings: Settings, token: str, title: str, body: str, data: dict[str, str]) -> DeliveryResult:  # pragma: no cover
    access = _fcm_access_token(settings)
    resp = httpx.post(
        f"https://fcm.googleapis.com/v1/projects/{settings.fcm_project_id}/messages:send",
        headers={"Authorization": f"Bearer {access}"},
        json={"message": {"token": token, "notification": {"title": title, "body": body}, "data": data}},
        timeout=10.0,
    )
    if resp.status_code >= 400:
        return DeliveryResult(ok=False, error=resp.text[:300])
    return DeliveryResult(ok=True, provider_ref=resp.json().get("name"))


def whatsapp_configured(settings: Settings) -> bool:
    return bool(settings.whatsapp_access_token and settings.whatsapp_phone_number_id and settings.whatsapp_emergency_template_name and not settings.is_test)


def send_whatsapp_template(settings: Settings, phone: str, template_name: str, params: list[str]) -> DeliveryResult:
    if not whatsapp_configured(settings):
        return DeliveryResult(ok=True, simulated=True, provider_ref="dev-whatsapp")
    try:
        whatsapp_breaker.before_call()
        payload = {
            "messaging_product": "whatsapp",
            "to": phone.lstrip("+"),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": "en"},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}],
            },
        }
        resp = httpx.post(
            f"https://graph.facebook.com/v21.0/{settings.whatsapp_phone_number_id}/messages",
            headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
            json=payload,
            timeout=10.0,
        )
        if resp.status_code >= 500:
            whatsapp_breaker.record_failure(f"http_{resp.status_code}")
            return DeliveryResult(ok=False, error=resp.text[:300])
        whatsapp_breaker.record_success()
        if resp.status_code >= 400:
            return DeliveryResult(ok=False, error=resp.text[:300])
        data = resp.json()
        ref = (data.get("messages") or [{}])[0].get("id")
        return DeliveryResult(ok=True, provider_ref=ref)
    except CircuitOpenError as exc:
        return DeliveryResult(ok=False, error=str(exc)[:300])
    except Exception as exc:
        whatsapp_breaker.record_failure(type(exc).__name__)
        return DeliveryResult(ok=False, error=str(exc)[:300])


def mime_allowed(content_type: str, purpose: str) -> bool:
    content_type = (content_type or "").lower()
    if purpose in ("PROGRESS_PHOTO", "REPORT_ATTACHMENT", "MEMBER_PHOTO", "PRODUCT_IMAGE", "QUOTE_IMAGE"):
        return content_type in ("image/jpeg", "image/png", "image/webp")
    if purpose == "PRODUCT_MODEL":
        return content_type in ("model/gltf-binary", "application/octet-stream")
    if purpose in ("RECEIPT", "EXPORT", "BRAND_DERIVATIVE"):
        return content_type in ("application/pdf", "image/png", "image/jpeg", "image/webp")
    return False


def new_storage_key(prefix: str, filename: str) -> str:
    ext = Path(filename or "").suffix.lower()[:8]
    return f"{prefix}/{uuid.uuid4().hex}{ext}"
