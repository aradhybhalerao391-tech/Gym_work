"""Merchandise endpoints: catalogue admin, member reservations, owner fulfilment."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import (
    FileObject,
    MerchOrder,
    Product,
    ProductImage,
    ProductModel,
    ProductVariant,
    StockMovement,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import cache, providers
from ..common import run_idempotent
from ..config import get_settings
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member, require_owner
from ..errors import unprocessable
from ..serializers import dt, product_variant_out, s
from ..services import merch as svc

router = APIRouter(tags=["merchandise"])


def _movement_out(m: StockMovement, variant: ProductVariant | None = None) -> dict[str, Any]:
    out = {
        "id": s(m.id),
        "variant_id": s(m.variant_id),
        "delta_on_hand": m.delta_on_hand,
        "delta_reserved": m.delta_reserved,
        "reason": m.reason,
        "reference_type": m.reference_type,
        "reference_id": m.reference_id,
        "note": m.note,
        "actor_user_id": s(m.actor_user_id) if m.actor_user_id else None,
        "created_at": dt(m.created_at),
    }
    if variant is not None:
        out["variant"] = {"size": variant.size, "sku": variant.sku}
    return out


def _image_out(db: Session, img: ProductImage) -> dict[str, Any]:
    f = db.get(FileObject, img.file_id)
    url = providers.public_file_url(get_settings(), f.object_key) if f is not None and f.status == "READY" and f.is_public else None
    return {"id": s(img.id), "file_id": s(img.file_id), "alt_text": img.alt_text, "is_primary": img.is_primary, "url": url}


# ---------------------------------------------------------------------------
# Member
# ---------------------------------------------------------------------------


@router.get("/me/merchandise/orders")
def my_orders(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = db.scalars(select(MerchOrder).where(MerchOrder.member_user_id == ctx.user.id).order_by(MerchOrder.created_at.desc()).offset(offset).limit(limit + 1)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {"data": [svc.order_detail(db, o) for o in rows], "page": {"next_cursor": str(offset + limit) if has_more else None, "has_more": has_more}}


class OrderItemBody(BaseModel):
    variant_id: uuid.UUID
    quantity: int = Field(ge=1, le=10)


class OrderBody(BaseModel):
    items: list[OrderItemBody] = Field(min_length=1, max_length=10)
    notes: str | None = Field(default=None, max_length=500)


@router.post("/me/merchandise/orders", status_code=201)
def create_order(
    body: OrderBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    payload = {"items": [{"variant_id": str(i.variant_id), "quantity": i.quantity} for i in body.items], "notes": body.notes or ""}

    def handler() -> tuple[int, Any]:
        order = svc.create_order(
            db,
            ctx.user,
            items=[{"variant_id": i.variant_id, "quantity": i.quantity} for i in body.items],
            notes=body.notes,
            request_id=request_id(request),
            ip=client_ip(request),
        )
        return 201, svc.order_public(db, order)

    status_code, result, replayed = run_idempotent(
        db, key=idempotency_key, user_id=ctx.user.id, endpoint="POST /me/merchandise/orders", payload=payload, handler=handler
    )
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


@router.get("/me/merchandise/orders/{order_id}")
def my_order(order_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    order = svc.member_order(db, ctx.user, order_id)
    return svc.order_detail(db, order)


@router.post("/me/merchandise/orders/{order_id}/cancel")
def cancel_my_order(order_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    order = svc.cancel_order_member(db, ctx.user, order_id, request_id=request_id(request), ip=client_ip(request))
    return svc.order_detail(db, order)


@router.post("/me/merchandise/orders/{order_id}/confirm-pickup")
def confirm_pickup(order_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    order = svc.confirm_pickup_intent(db, ctx.user, order_id)
    return svc.order_detail(db, order)


# ---------------------------------------------------------------------------
# Owner: catalogue
# ---------------------------------------------------------------------------


@router.get("/owner/merchandise/products")
def owner_products(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = db.scalars(select(Product).order_by(Product.created_at.desc())).all()
    products = [svc.product_payload(db, p, include_inactive=True) for p in rows]
    for p, out in zip(rows, products, strict=True):
        images = db.scalars(select(ProductImage).where(ProductImage.product_id == p.id)).all()
        out["images"] = [_image_out(db, img) for img in images]
        models = db.scalars(select(ProductModel).where(ProductModel.product_id == p.id).order_by(ProductModel.uploaded_at.desc().nullslast())).all()
        out["model_uploads"] = [
            {"id": s(m.id), "file_id": s(m.file_id) if m.file_id else None, "status": m.status, "uploaded_at": dt(m.uploaded_at), "approved_at": dt(m.approved_at)}
            for m in models
        ]
    return {"data": products, "count": len(products)}


class ProductBody(BaseModel):
    slug: str = Field(min_length=3, max_length=80)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=3000)


@router.post("/owner/merchandise/products", status_code=201)
def owner_create_product(body: ProductBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = svc.create_product(db, ctx.user, slug=body.slug, name=body.name, description=body.description, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_products(p.slug)
    return svc.product_payload(db, p, include_inactive=True)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=3000)
    active: bool | None = None
    is_active: bool | None = None


@router.patch("/owner/merchandise/products/{product_id}")
def owner_update_product(product_id: uuid.UUID, body: ProductPatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = svc.get_product(db, product_id)
    active = body.active if body.active is not None else body.is_active
    data = body.model_dump()
    if "is_active" in data and "active" not in data:
        data["active"] = active
    p = svc.update_product(db, ctx.user, p, name=body.name, description=body.description, active=active, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_products(p.slug)
    return svc.product_payload(db, p, include_inactive=True)


class VariantBody(BaseModel):
    size: str = Field(min_length=1, max_length=16)
    sku: str = Field(min_length=3, max_length=60)
    price: Decimal | None = None
    price_inr: Decimal | None = None
    stock_on_hand: int = Field(default=0, ge=0, le=100000)


@router.post("/owner/merchandise/products/{product_id}/variants", status_code=201)
def owner_create_variant(product_id: uuid.UUID, body: VariantBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = svc.get_product(db, product_id)
    price = body.price_inr if body.price_inr is not None else body.price
    if price is None:
        raise unprocessable("PRICE_REQUIRED", "A price is required.")
    v = svc.create_variant(db, ctx.user, p, size=body.size, sku=body.sku, price=price, stock_on_hand=body.stock_on_hand, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_products(p.slug)
    return product_variant_out(v)


class VariantPatch(BaseModel):
    price: Decimal | None = None
    price_inr: Decimal | None = None
    active: bool | None = None
    is_active: bool | None = None


@router.patch("/owner/merchandise/variants/{variant_id}")
def owner_update_variant(variant_id: uuid.UUID, body: VariantPatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    v = svc.get_variant(db, variant_id)
    price = body.price_inr if body.price_inr is not None else body.price
    active = body.active if body.active is not None else body.is_active
    v = svc.update_variant(db, ctx.user, v, price=price, active=active, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_products()
    return product_variant_out(v)


class StockBody(BaseModel):
    delta: int
    reason: str
    note: str = Field(min_length=3, max_length=500)


@router.post("/owner/merchandise/variants/{variant_id}/stock")
def owner_adjust_stock(variant_id: uuid.UUID, body: StockBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    v = svc.get_variant(db, variant_id)
    v = svc.adjust_stock(db, ctx.user, v, delta=body.delta, reason=body.reason, note=body.note, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_products()
    movement = db.scalar(select(StockMovement).where(StockMovement.variant_id == v.id).order_by(StockMovement.created_at.desc()).limit(1))
    return {"variant": product_variant_out(v), "movement": _movement_out(movement, v) if movement else None}


class ImageBody(BaseModel):
    file_id: uuid.UUID
    alt_text: str = Field(default="", max_length=200)
    sort_order: int | None = None
    is_primary: bool = False


@router.post("/owner/merchandise/products/{product_id}/images", status_code=201)
def owner_attach_image(product_id: uuid.UUID, body: ImageBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = svc.get_product(db, product_id)
    img = svc.attach_image(db, ctx.user, p, file_id=body.file_id, alt_text=body.alt_text or p.name, is_primary=body.is_primary, request_id=request_id(request), ip=client_ip(request))
    return _image_out(db, img)


class ModelBody(BaseModel):
    file_id: uuid.UUID


@router.post("/owner/merchandise/products/{product_id}/model", status_code=201)
def owner_attach_model(product_id: uuid.UUID, body: ModelBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = svc.get_product(db, product_id)
    m = svc.attach_model(db, ctx.user, p, file_id=body.file_id, request_id=request_id(request), ip=client_ip(request))
    return {"id": s(m.id), "product_id": s(m.product_id), "file_id": s(m.file_id), "status": m.status, "uploaded_at": dt(m.uploaded_at), "model_3d_status": p.model_status}


class ModelReviewBody(BaseModel):
    approve: bool


@router.post("/owner/merchandise/products/{product_id}/model/review")
def owner_review_model(product_id: uuid.UUID, body: ModelReviewBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    p = svc.get_product(db, product_id)
    m = svc.review_model(db, ctx.user, p, approve=body.approve, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_products(p.slug)
    return {"id": s(m.id), "status": m.status, "approved_at": dt(m.approved_at), "model_3d_status": p.model_status}


# ---------------------------------------------------------------------------
# Owner: orders & stock
# ---------------------------------------------------------------------------


@router.get("/owner/merchandise/orders")
def owner_orders(
    status: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    stmt = select(MerchOrder, User).join(User, User.id == MerchOrder.member_user_id)
    count_stmt = select(func.count()).select_from(MerchOrder)
    if status:
        stmt = stmt.where(MerchOrder.status == status.upper())
        count_stmt = count_stmt.where(MerchOrder.status == status.upper())
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(MerchOrder.created_at.desc()).offset(offset).limit(limit)).all()
    data = []
    for o, u in rows:
        out = svc.order_public(db, o, member=u)
        out["payment_status"] = "PAID" if o.payment_id else "UNPAID"
        data.append(out)
    return {"data": data, "total": total, "page": {"limit": limit, "offset": offset, "has_more": offset + limit < total, "next_offset": offset + limit if offset + limit < total else None}}


@router.get("/owner/merchandise/orders/{order_id}")
def owner_order(order_id: uuid.UUID, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    order = svc.get_order(db, order_id)
    member = db.get(User, order.member_user_id)
    out = svc.order_detail(db, order)
    if member is not None:
        out["member"] = {"id": s(member.id), "full_name": member.full_name, "phone": member.phone}
    return out


class OrderStatusBody(BaseModel):
    status: str = Field(min_length=3, max_length=24)
    reason: str | None = Field(default=None, max_length=500)


@router.patch("/owner/merchandise/orders/{order_id}")
def owner_update_order(order_id: uuid.UUID, body: OrderStatusBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    order = svc.update_order_owner(db, ctx.user, order_id, status=body.status, reason=body.reason, request_id=request_id(request), ip=client_ip(request))
    return svc.order_detail(db, order)


class RecordPaymentBody(BaseModel):
    method: str = Field(default="CASH", max_length=16)
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)


@router.post("/owner/merchandise/orders/{order_id}/record-payment")
def owner_record_payment(
    order_id: uuid.UUID,
    body: RecordPaymentBody,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    payload = body.model_dump()

    def handler() -> tuple[int, Any]:
        order, payment = svc.record_order_payment(
            db, ctx.user, order_id, method=body.method, reference=body.reference, notes=body.notes, request_id=request_id(request), ip=client_ip(request)
        )
        from ..serializers import payment_out

        return 200, {**svc.order_detail(db, order), "payment": payment_out(payment), "payment_status": "PAID"}

    status_code, result, replayed = run_idempotent(
        db, key=idempotency_key, user_id=ctx.user.id, endpoint=f"POST /owner/merchandise/orders/{order_id}/record-payment", payload=payload, handler=handler
    )
    response.status_code = status_code
    if isinstance(result, dict):
        result = {**result, "idempotent_replay": replayed}
    return result


@router.get("/owner/merchandise/stock-movements")
def stock_movements(
    variant_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    stmt = select(StockMovement)
    count_stmt = select(func.count()).select_from(StockMovement)
    if variant_id:
        stmt = stmt.where(StockMovement.variant_id == variant_id)
        count_stmt = count_stmt.where(StockMovement.variant_id == variant_id)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.order_by(StockMovement.created_at.desc()).offset(offset).limit(limit)).all()
    variant_ids = {m.variant_id for m in rows}
    variants = {v.id: v for v in db.scalars(select(ProductVariant).where(ProductVariant.id.in_(variant_ids))).all()} if variant_ids else {}
    return {"data": [_movement_out(m, variants.get(m.variant_id)) for m in rows], "total": total}
