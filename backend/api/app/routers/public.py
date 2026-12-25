"""Public endpoints: health, plans, quote, announcements, catalogue, brand metadata."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response
from rg_db.models import Plan
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import cache, providers, ratelimit
from ..config import get_settings
from ..db import get_db
from ..serializers import announcement_out, plan_out
from ..services import engagement as engage
from ..services import merch as merch_service

router = APIRouter(tags=["public"])


@router.get("/health/live")
def health_live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
def health_ready(response: Response, db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    settings = get_settings()
    checks: dict[str, dict[str, Any]] = {}
    ok = True
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"ok": True}
    except Exception as exc:  # pragma: no cover - exercised when DB is down
        ok = False
        checks["database"] = {"ok": False, "error": type(exc).__name__}
    try:
        checks["redis"] = {"ok": bool(ratelimit.redis_health())}
        ok = ok and checks["redis"]["ok"]
    except Exception as exc:  # pragma: no cover
        ok = False
        checks["redis"] = {"ok": False, "error": type(exc).__name__}
    try:
        key = f"health/{uuid.uuid4().hex}.txt"
        providers.storage_put(settings, settings.storage_private_bucket, key, b"ok", "text/plain")
        read = providers.storage_read(settings, settings.storage_private_bucket, key)
        providers.storage_delete(settings, settings.storage_private_bucket, key)
        storage_ok = read == b"ok"
        checks["storage"] = {"ok": storage_ok}
        ok = ok and storage_ok
    except Exception as exc:  # pragma: no cover
        ok = False
        checks["storage"] = {"ok": False, "error": type(exc).__name__}
    if not ok:
        response.status_code = 503
    return {"status": "ready" if ok else "degraded", "checks": checks, "time": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}


@router.get("/public/plans")
def public_plans(db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    cached = cache.cache_get(cache.KEY_PUBLIC_PLANS)
    if isinstance(cached, list):
        return cached
    rows = db.scalars(select(Plan).where(Plan.active.is_(True)).order_by(Plan.sort_order, Plan.price)).all()
    out = []
    for p in rows:
        d = plan_out(p)
        d["price_inr"] = d["price"]
        d["description"] = f"{p.duration_days} days of full gym access, billed once."
        out.append(d)
    cache.cache_set(cache.KEY_PUBLIC_PLANS, out, get_settings().cache_ttl_plans_seconds)
    return out


@router.get("/public/quotes/today")
def public_quote(lang: str = "EN", db: Session = Depends(get_db, scope="function")) -> Any:
    quote = engage.quote_of_day(db, (lang or "EN").upper())
    if quote is None:
        return Response(status_code=204)
    return {"quote": quote}


@router.get("/public/announcements")
def public_announcements(db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cached = cache.cache_get(cache.KEY_PUBLIC_ANNOUNCEMENTS)
    if isinstance(cached, dict):
        return cached
    rows = engage.public_announcements(db)
    payload = {"data": [announcement_out(a) for a in rows]}
    cache.cache_set(cache.KEY_PUBLIC_ANNOUNCEMENTS, payload, get_settings().cache_ttl_announcements_seconds)
    return payload


@router.get("/public/merchandise/products")
def public_products(db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cached = cache.cache_get(cache.KEY_PUBLIC_PRODUCTS)
    if isinstance(cached, dict):
        return cached
    products = merch_service.public_products(db)
    payload = {"data": products, "count": len(products)}
    cache.cache_set(cache.KEY_PUBLIC_PRODUCTS, payload, get_settings().cache_ttl_products_seconds)
    return payload


@router.get("/public/merchandise/products/{slug}")
def public_product(slug: str, db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    key = cache.product_key(slug)
    cached = cache.cache_get(key)
    if isinstance(cached, dict):
        return cached
    p = merch_service.public_product(db, slug)
    # API-spec friendly aliases for the honest 3D state.
    p["3d_status"] = p["model_3d_status"]
    cache.cache_set(key, p, get_settings().cache_ttl_products_seconds)
    return p


@router.get("/public/brand")
def public_brand() -> dict[str, Any]:
    return {
        "name": "ROYAL GYM",
        "tagline": "Train with intent.",
        "colors": {
            "obsidian": "#101113",
            "charcoal": "#191A1D",
            "gold": "#D6B56D",
            "ivory": "#F2EFE7",
            "stone": "#99958B",
            "bronze": "#8B683A",
        },
        "assets": {
            "logo": {"path": "/brand/logo.jpeg", "original": True, "note": "Original brand logo file, unmodified."},
            "tshirt_front": {"path": "/brand/tshirt-front.jpeg", "original": True, "note": "Raw source photograph supplied by the gym. Not a studio product render."},
            "tshirt_back": {"path": "/brand/tshirt-back.jpeg", "original": True, "note": "Raw source photograph; print on the shirt appears upside down in the supplied source."},
        },
        "model_3d": {
            "status": "AVAILABLE",
            "note": "The member storefront includes a bundled UV-mapped ROYAL GYM Tee model; uploaded replacement models still require explicit owner approval.",
        },
    }
