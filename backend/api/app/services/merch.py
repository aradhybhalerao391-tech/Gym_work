"""Merchandise: catalogue, variants, stock, reservations, orders and pickup."""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from rg_db.models import (
    FileObject,
    MerchOrder,
    MerchOrderItem,
    Payment,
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
from ..common import get_setting, write_audit
from ..config import get_settings
from ..errors import conflict, not_found, unprocessable
from ..serializers import order_out, product_variant_out
from ..timeutil import utcnow
from .billing import _notify_owners, notify

ORDER_TRANSITIONS: dict[str, set[str]] = {
    "RESERVED": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"READY_FOR_PICKUP", "CANCELLED"},
    "READY_FOR_PICKUP": {"FULFILLED", "CANCELLED"},
    "FULFILLED": set(),
    "CANCELLED": set(),
    "EXPIRED": set(),
}


def _public_url(db: Session, file_id: uuid.UUID | None) -> str | None:
    if file_id is None:
        return None
    f = db.get(FileObject, file_id)
    if f is None or f.status != "READY":
        return None
    return providers.public_file_url(get_settings(), f.object_key)


def _build_product_payload(
    product: Product,
    variants: list[ProductVariant],
    images: list[ProductImage],
    latest_model: ProductModel | None,
    files_by_id: dict[uuid.UUID, FileObject],
) -> dict[str, Any]:
    settings = get_settings()

    def _file_url(fid: uuid.UUID | None) -> str | None:
        if fid is None:
            return None
        f = files_by_id.get(fid)
        if f is None or f.status != "READY":
            return None
        return providers.public_file_url(settings, f.object_key)

    sorted_images = sorted(images, key=lambda i: (not i.is_primary, i.alt_text))
    approved = latest_model is not None and latest_model.status == "APPROVED" and product.model_status == "APPROVED"
    model_url = _file_url(latest_model.file_id) if approved and latest_model and latest_model.file_id else None
    return {
        "id": str(product.id),
        "slug": product.slug,
        "name": product.name,
        "description": product.description or "",
        "active": product.active,
        "model_status": product.model_status,
        "model_3d_status": "AVAILABLE" if approved and model_url else "UNAVAILABLE",
        "model_url": model_url,
        "model_note": None if approved and model_url else "Owner-managed 3D preview unavailable until an approved UV-mapped garment model is published.",
        "images": [
            {"id": str(img.id), "file_id": str(img.file_id), "alt_text": img.alt_text, "is_primary": img.is_primary, "url": _file_url(img.file_id)}
            for img in sorted_images
        ],
        "variants": [product_variant_out(v) for v in variants],
        "created_at": product.created_at.isoformat() if product.created_at else None,
    }


def product_payload(db: Session, product: Product, *, include_inactive: bool = False) -> dict[str, Any]:
    return products_payload(db, [product], include_inactive=include_inactive)[0]


def products_payload(db: Session, products: list[Product], *, include_inactive: bool = False) -> list[dict[str, Any]]:
    if not products:
        return []
    pids = [p.id for p in products]
    vstmt = select(ProductVariant).where(ProductVariant.product_id.in_(pids)).order_by(ProductVariant.price, ProductVariant.size)
    if not include_inactive:
        vstmt = vstmt.where(ProductVariant.active.is_(True))
    variants_by_pid: dict[uuid.UUID, list[ProductVariant]] = {pid: [] for pid in pids}
    for v in db.scalars(vstmt).all():
        variants_by_pid[v.product_id].append(v)

    images_by_pid: dict[uuid.UUID, list[ProductImage]] = {pid: [] for pid in pids}
    file_ids: set[uuid.UUID] = set()
    for img in db.scalars(select(ProductImage).where(ProductImage.product_id.in_(pids))).all():
        images_by_pid[img.product_id].append(img)
        if img.file_id:
            file_ids.add(img.file_id)

    latest_model_by_pid: dict[uuid.UUID, ProductModel] = {}
    for m in db.scalars(select(ProductModel).where(ProductModel.product_id.in_(pids)).order_by(ProductModel.uploaded_at.desc().nullslast())).all():
        if m.product_id not in latest_model_by_pid:
            latest_model_by_pid[m.product_id] = m
            if m.file_id:
                file_ids.add(m.file_id)

    files_by_id: dict[uuid.UUID, FileObject] = {}
    if file_ids:
        for f in db.scalars(select(FileObject).where(FileObject.id.in_(file_ids))).all():
            files_by_id[f.id] = f

    return [
        _build_product_payload(p, variants_by_pid.get(p.id, []), images_by_pid.get(p.id, []), latest_model_by_pid.get(p.id), files_by_id)
        for p in products
    ]


def public_products(db: Session) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.created_at)).all())
    return products_payload(db, rows)


def public_product(db: Session, slug: str) -> dict[str, Any]:
    p = db.scalar(select(Product).where(Product.slug == slug, Product.active.is_(True)))
    if p is None:
        raise not_found("Product not found.")
    return product_payload(db, p)


def _lock_variant(db: Session, variant_id: uuid.UUID) -> ProductVariant | None:
    return db.execute(select(ProductVariant).where(ProductVariant.id == variant_id).with_for_update()).scalar_one_or_none()


def _lock_order(db: Session, order_id: uuid.UUID) -> MerchOrder | None:
    return db.execute(select(MerchOrder).where(MerchOrder.id == order_id).with_for_update()).scalar_one_or_none()


def _order_items(db: Session, order_id: uuid.UUID) -> list[MerchOrderItem]:
    return list(db.scalars(select(MerchOrderItem).where(MerchOrderItem.order_id == order_id).order_by(MerchOrderItem.product_name)).all())


def _new_order_number(db: Session) -> str:
    for _ in range(8):
        candidate = "RG-M-" + secrets.token_hex(3).upper()
        if db.scalar(select(MerchOrder.id).where(MerchOrder.order_number == candidate)) is None:
            return candidate
    raise conflict("ORDER_NUMBER_EXHAUSTED", "Could not allocate an order number. Try again.")


def release_reservation(db: Session, order: MerchOrder, *, reason: str = "RELEASE", note: str | None = None, actor_id: uuid.UUID | None = None) -> None:
    items = _order_items(db, order.id)
    for item in sorted(items, key=lambda i: str(i.variant_id)):
        variant = _lock_variant(db, item.variant_id)
        if variant is None:
            continue
        release_qty = min(item.quantity, variant.stock_reserved)
        variant.stock_reserved -= release_qty
        db.add(
            StockMovement(
                variant_id=variant.id,
                delta_on_hand=0,
                delta_reserved=-release_qty,
                reason=reason,
                reference_type="MERCH_ORDER",
                reference_id=str(order.id),
                note=note or f"Order {order.order_number}",
                actor_user_id=actor_id,
            )
        )
    db.flush()


def create_order(
    db: Session,
    member: User,
    *,
    items: list[dict[str, Any]],
    notes: str | None,
    request_id: str | None = None,
    ip: str | None = None,
) -> MerchOrder:
    if not items:
        raise unprocessable("EMPTY_ORDER", "Add at least one item to reserve.")
    if len(items) > 10:
        raise unprocessable("TOO_MANY_ITEMS", "An order can contain at most 10 line items.")
    seen: set[uuid.UUID] = set()
    normalised: list[tuple[uuid.UUID, int]] = []
    for row in items:
        try:
            vid = row["variant_id"] if isinstance(row.get("variant_id"), uuid.UUID) else uuid.UUID(str(row.get("variant_id")))
        except Exception as exc:
            raise unprocessable("INVALID_VARIANT", "One of the selected sizes is invalid.") from exc
        qty = int(row.get("quantity") or 0)
        if qty < 1 or qty > 10:
            raise unprocessable("INVALID_QUANTITY", "Quantity must be between 1 and 10 per size.")
        if vid in seen:
            raise unprocessable("DUPLICATE_VARIANT", "Each size can appear only once in an order.")
        seen.add(vid)
        normalised.append((vid, qty))

    # Lock variants in a stable order to avoid deadlocks between concurrent checkouts.
    locked: dict[uuid.UUID, ProductVariant] = {}
    for vid, _ in sorted(normalised, key=lambda r: str(r[0])):
        v = _lock_variant(db, vid)
        if v is None or not v.active:
            raise conflict("VARIANT_UNAVAILABLE", "One of the selected sizes is no longer available.")
        product = db.get(Product, v.product_id)
        if product is None or not product.active:
            raise conflict("VARIANT_UNAVAILABLE", "One of the selected products is no longer available.")
        locked[vid] = v

    lines: list[tuple[ProductVariant, Product, int]] = []
    total = Decimal("0")
    for vid, qty in normalised:
        v = locked[vid]
        available = v.stock_on_hand - v.stock_reserved
        if available < qty:
            p = db.get(Product, v.product_id)
            raise conflict(
                "INSUFFICIENT_STOCK",
                f"Only {max(available, 0)} left in size {v.size} for {p.name if p else 'this product'}.",
                {"variant_id": str(v.id), "size": v.size, "available": max(available, 0), "requested": qty},
            )
        lines.append((v, db.get(Product, v.product_id), qty))
        total += Decimal(v.price) * qty

    hours = int(get_setting(db, "merch_reservation_hours", 72))
    now = utcnow()
    order = MerchOrder(
        member_user_id=member.id,
        order_number=_new_order_number(db),
        status="RESERVED",
        total=total,
        payment_method="PAY_AT_PICKUP",
        pickup_code=f"{secrets.randbelow(1_000_000):06d}",
        reserved_until=now + timedelta(hours=hours),
        notes=(notes or "").strip()[:500] or None,
    )
    db.add(order)
    db.flush()
    for v, product, qty in lines:
        v.stock_reserved += qty
        db.add(
            MerchOrderItem(
                order_id=order.id,
                variant_id=v.id,
                product_name=product.name,
                size=v.size,
                unit_price=v.price,
                quantity=qty,
            )
        )
        db.add(
            StockMovement(
                variant_id=v.id,
                delta_on_hand=0,
                delta_reserved=qty,
                reason="RESERVATION",
                reference_type="MERCH_ORDER",
                reference_id=str(order.id),
                note=f"Reserved for order {order.order_number}",
                actor_user_id=member.id,
            )
        )
    db.flush()
    _notify_owners(
        db,
        "ORDER_CREATED",
        "New merchandise reservation",
        f"{member.full_name} reserved {order.order_number} — ₹{total:.0f}. Reserved until {order.reserved_until.strftime('%d %b, %H:%M UTC')}.",
        f"/merchandise?open={order.id}",
    )
    write_audit(
        db,
        member,
        "merch.order_created",
        entity_type="merch_order",
        entity_id=order.id,
        after={"order_number": order.order_number, "total": f"{total:.2f}", "items": len(lines)},
        request_id=request_id,
        ip=ip,
    )
    cache.invalidate_products()
    return order


def member_order(db: Session, member: User, order_id: uuid.UUID) -> MerchOrder:
    o = db.get(MerchOrder, order_id)
    if o is None or o.member_user_id != member.id:
        raise not_found("Order not found.")
    return o


def cancel_order_member(db: Session, member: User, order_id: uuid.UUID, request_id: str | None = None, ip: str | None = None) -> MerchOrder:
    order = _lock_order(db, order_id)
    if order is None or order.member_user_id != member.id:
        raise not_found("Order not found.")
    if order.status != "RESERVED":
        raise conflict("INVALID_STATE", f"Only a reserved order can be cancelled by the member (currently {order.status}).")
    release_reservation(db, order, reason="RELEASE", note="Cancelled by member", actor_id=member.id)
    order.status = "CANCELLED"
    order.updated_at = utcnow()
    write_audit(db, member, "merch.order_cancelled", entity_type="merch_order", entity_id=order.id, before={"status": "RESERVED"}, after={"status": "CANCELLED"}, request_id=request_id, ip=ip)
    db.flush()
    cache.invalidate_products()
    return order


def confirm_pickup_intent(db: Session, member: User, order_id: uuid.UUID) -> MerchOrder:
    order = _lock_order(db, order_id)
    if order is None or order.member_user_id != member.id:
        raise not_found("Order not found.")
    if order.status not in ("RESERVED", "CONFIRMED", "READY_FOR_PICKUP"):
        raise conflict("INVALID_STATE", f"Order is {order.status}.")
    if order.status == "RESERVED":
        order.status = "CONFIRMED"
        order.updated_at = utcnow()
        _notify_owners(db, "ORDER_PICKUP_INTENT", "Member plans to pick up an order", f"{member.full_name} confirmed pickup intent for {order.order_number}.", f"/merchandise?open={order.id}")
    db.flush()
    return order


def _append_note(existing: str | None, extra: str) -> str:
    return (f"{existing} | {extra}" if existing else extra)[:1000]


def update_order_owner(
    db: Session,
    owner: User,
    order_id: uuid.UUID,
    *,
    status: str,
    reason: str | None,
    request_id: str | None = None,
    ip: str | None = None,
) -> MerchOrder:
    target = (status or "").upper()
    order = _lock_order(db, order_id)
    if order is None:
        raise not_found("Order not found.")
    before = order.status
    if target == order.status:
        return order
    if target not in ORDER_TRANSITIONS.get(order.status, set()):
        raise conflict("INVALID_TRANSITION", f"An order cannot move from {order.status} to {target}.")
    member = db.get(User, order.member_user_id)
    now = utcnow()
    if target == "FULFILLED":
        if order.payment_id is None:
            raise conflict("PAYMENT_REQUIRED", "Record the payment before marking the order fulfilled.")
        for item in sorted(_order_items(db, order.id), key=lambda i: str(i.variant_id)):
            v = _lock_variant(db, item.variant_id)
            if v is None or v.stock_reserved < item.quantity or v.stock_on_hand < item.quantity:
                raise conflict("STOCK_INCONSISTENT", "Reserved stock no longer covers this order. Contact support before fulfilling.")
            v.stock_reserved -= item.quantity
            v.stock_on_hand -= item.quantity
            db.add(
                StockMovement(
                    variant_id=v.id,
                    delta_on_hand=-item.quantity,
                    delta_reserved=-item.quantity,
                    reason="SALE",
                    reference_type="MERCH_ORDER",
                    reference_id=str(order.id),
                    note=reason or f"Fulfilled order {order.order_number}",
                    actor_user_id=owner.id,
                )
            )
    elif target == "CANCELLED" and order.status in ("RESERVED", "CONFIRMED", "READY_FOR_PICKUP"):
        release_reservation(db, order, reason="RELEASE", note=reason or "Cancelled by gym team", actor_id=owner.id)
    order.status = target
    order.updated_at = now
    if reason:
        order.notes = _append_note(order.notes, f"{target}: {reason}")
    messages = {
        "CONFIRMED": ("Order confirmed", f"Your order {order.order_number} is confirmed. Pay ₹{order.total:.0f} at pickup."),
        "READY_FOR_PICKUP": ("Order ready for pickup", f"Your order {order.order_number} is ready. Show pickup code {order.pickup_code} at the desk."),
        "FULFILLED": ("Order completed", f"Your order {order.order_number} has been handed over. Thank you for training with ROYAL GYM."),
        "CANCELLED": ("Order cancelled", f"Your order {order.order_number} was cancelled. {reason or ''}".strip()),
    }
    if target in messages and member is not None:
        title, body = messages[target]
        notify(db, member.id, f"ORDER_{target}", title, body, "/merchandise/orders")
    write_audit(
        db,
        owner,
        "merch.order_status_changed",
        entity_type="merch_order",
        entity_id=order.id,
        reason=reason,
        before={"status": before},
        after={"status": target},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return order


def record_order_payment(
    db: Session,
    owner: User,
    order_id: uuid.UUID,
    *,
    method: str,
    reference: str | None,
    notes: str | None,
    request_id: str | None = None,
    ip: str | None = None,
) -> tuple[MerchOrder, Payment]:
    method = (method or "").upper()
    if method not in ("CASH", "OTHER"):
        raise unprocessable("VALIDATION_ERROR", "Payment method must be CASH or OTHER.")
    order = _lock_order(db, order_id)
    if order is None:
        raise not_found("Order not found.")
    if order.payment_id is not None:
        existing = db.get(Payment, order.payment_id)
        if existing is not None:
            return order, existing
    if order.status not in ("RESERVED", "CONFIRMED", "READY_FOR_PICKUP"):
        raise conflict("INVALID_STATE", f"Payment cannot be recorded for an order that is {order.status}.")
    now = utcnow()
    payment = Payment(
        member_user_id=order.member_user_id,
        purpose="MERCHANDISE",
        provider="OFFLINE",
        status="CAPTURED",
        amount=order.total,
        currency="INR",
        merch_order_id=order.id,
        provider_payment_id=f"offline_merch_{uuid.uuid4().hex[:18]}",
        method=method,
        signature_verified=False,
        simulated=False,
        notes="; ".join(x for x in [f"Offline {method}" + (f" ref {reference}" if reference else ""), notes or "", f"Order {order.order_number}"] if x),
        created_by_user_id=owner.id,
        captured_at=now,
    )
    db.add(payment)
    db.flush()
    order.payment_id = payment.id
    order.updated_at = now
    write_audit(
        db,
        owner,
        "merch.order_payment_recorded",
        entity_type="merch_order",
        entity_id=order.id,
        reason=notes or reference,
        after={"payment_id": str(payment.id), "amount": f"{order.total:.2f}", "method": method},
        request_id=request_id,
        ip=ip,
    )
    notify(db, order.member_user_id, "ORDER_PAYMENT_RECORDED", "Payment recorded", f"Payment of ₹{order.total:.0f} received for order {order.order_number}.", "/merchandise/orders")
    db.flush()
    return order, payment


# ---------------------------------------------------------------------------
# Catalogue management
# ---------------------------------------------------------------------------


def _slug_ok(slug: str) -> bool:
    import re

    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,78}[a-z0-9]", slug or ""))


def create_product(db: Session, owner: User, *, slug: str, name: str, description: str, request_id: str | None = None, ip: str | None = None) -> Product:
    slug = (slug or "").strip().lower()
    name = (name or "").strip()
    if not _slug_ok(slug):
        raise unprocessable("INVALID_SLUG", "Slug must be 3–80 lowercase letters, numbers or hyphens.")
    if len(name) < 2 or len(name) > 120:
        raise unprocessable("INVALID_NAME", "Product name must be 2–120 characters.")
    if db.scalar(select(Product.id).where(Product.slug == slug)) is not None:
        raise conflict("SLUG_EXISTS", "A product with this slug already exists.")
    p = Product(slug=slug, name=name, description=(description or "").strip(), active=True, model_status="MISSING")
    db.add(p)
    db.flush()
    write_audit(db, owner, "merch.product_created", entity_type="product", entity_id=p.id, after={"slug": slug, "name": name}, request_id=request_id, ip=ip)
    return p


def update_product(db: Session, owner: User, product: Product, *, name: str | None, description: str | None, active: bool | None, request_id: str | None = None, ip: str | None = None) -> Product:
    before = {"name": product.name, "active": product.active}
    if name is not None:
        if len(name.strip()) < 2:
            raise unprocessable("INVALID_NAME", "Product name must be at least 2 characters.")
        product.name = name.strip()[:120]
    if description is not None:
        product.description = description.strip()
    if active is not None:
        product.active = active
    product.updated_at = utcnow()
    write_audit(db, owner, "merch.product_updated", entity_type="product", entity_id=product.id, before=before, after={"name": product.name, "active": product.active}, request_id=request_id, ip=ip)
    db.flush()
    return product


def create_variant(db: Session, owner: User, product: Product, *, size: str, sku: str, price: Decimal, stock_on_hand: int, request_id: str | None = None, ip: str | None = None) -> ProductVariant:
    size = (size or "").strip().upper()
    sku = (sku or "").strip().upper()
    if not size or len(size) > 16:
        raise unprocessable("INVALID_SIZE", "Size is required (max 16 characters).")
    if len(sku) < 3 or len(sku) > 60:
        raise unprocessable("INVALID_SKU", "SKU must be 3–60 characters.")
    if Decimal(price) < 0 or Decimal(price) > Decimal("100000"):
        raise unprocessable("INVALID_PRICE", "Price must be between 0 and 100000.")
    if stock_on_hand < 0:
        raise unprocessable("INVALID_STOCK", "Stock cannot be negative.")
    if db.scalar(select(ProductVariant.id).where(ProductVariant.sku == sku)) is not None:
        raise conflict("SKU_EXISTS", "A variant with this SKU already exists.")
    if db.scalar(select(ProductVariant.id).where(ProductVariant.product_id == product.id, ProductVariant.size == size)) is not None:
        raise conflict("SIZE_EXISTS", "This product already has that size.")
    v = ProductVariant(product_id=product.id, size=size, sku=sku, price=Decimal(price), stock_on_hand=stock_on_hand, stock_reserved=0, active=True)
    db.add(v)
    db.flush()
    if stock_on_hand > 0:
        db.add(StockMovement(variant_id=v.id, delta_on_hand=stock_on_hand, delta_reserved=0, reason="RESTOCK", note="Initial stock", actor_user_id=owner.id))
    write_audit(db, owner, "merch.variant_created", entity_type="product_variant", entity_id=v.id, after={"product_id": str(product.id), "size": size, "sku": sku, "price": f"{Decimal(price):.2f}", "stock_on_hand": stock_on_hand}, request_id=request_id, ip=ip)
    db.flush()
    return v


def update_variant(db: Session, owner: User, variant: ProductVariant, *, price: Decimal | None, active: bool | None, request_id: str | None = None, ip: str | None = None) -> ProductVariant:
    before = {"price": f"{variant.price:.2f}", "active": variant.active}
    if price is not None:
        if Decimal(price) < 0 or Decimal(price) > Decimal("100000"):
            raise unprocessable("INVALID_PRICE", "Price must be between 0 and 100000.")
        variant.price = Decimal(price)
    if active is not None:
        variant.active = active
    write_audit(db, owner, "merch.variant_updated", entity_type="product_variant", entity_id=variant.id, before=before, after={"price": f"{variant.price:.2f}", "active": variant.active}, request_id=request_id, ip=ip)
    db.flush()
    return variant


def adjust_stock(db: Session, owner: User, variant: ProductVariant, *, delta: int, reason: str, note: str, request_id: str | None = None, ip: str | None = None) -> ProductVariant:
    reason = (reason or "").upper()
    if reason not in ("RESTOCK", "ADJUSTMENT"):
        raise unprocessable("INVALID_REASON", "Reason must be RESTOCK or ADJUSTMENT.")
    if delta == 0:
        raise unprocessable("INVALID_DELTA", "Stock change cannot be zero.")
    if reason == "RESTOCK" and delta < 0:
        raise unprocessable("INVALID_DELTA", "RESTOCK must add stock. Use ADJUSTMENT to reduce stock.")
    if len((note or "").strip()) < 3:
        raise unprocessable("NOTE_REQUIRED", "A short note is required for stock changes.")
    v = _lock_variant(db, variant.id)
    assert v is not None
    new_on_hand = v.stock_on_hand + delta
    if new_on_hand < 0 or new_on_hand < v.stock_reserved:
        raise conflict("STOCK_CONFLICT", f"Stock would drop to {new_on_hand}, below the {v.stock_reserved} reserved for pending orders.")
    before = v.stock_on_hand
    v.stock_on_hand = new_on_hand
    db.add(
        StockMovement(
            variant_id=v.id,
            delta_on_hand=delta,
            delta_reserved=0,
            reason=reason,
            reference_type="MANUAL",
            note=note.strip()[:500],
            actor_user_id=owner.id,
        )
    )
    write_audit(db, owner, "merch.stock_adjusted", entity_type="product_variant", entity_id=v.id, reason=note, before={"stock_on_hand": before}, after={"stock_on_hand": new_on_hand, "delta": delta, "reason": reason}, request_id=request_id, ip=ip)
    db.flush()
    return v


def attach_image(db: Session, owner: User, product: Product, *, file_id: uuid.UUID, alt_text: str, is_primary: bool, request_id: str | None = None, ip: str | None = None) -> ProductImage:
    f = db.get(FileObject, file_id)
    if f is None or f.purpose != "PRODUCT_IMAGE" or f.status != "READY":
        raise unprocessable("INVALID_IMAGE", "Upload a product image first (purpose PRODUCT_IMAGE) and complete it.")
    existing_count = db.scalar(select(func.count()).select_from(ProductImage).where(ProductImage.product_id == product.id)) or 0
    make_primary = bool(is_primary) or int(existing_count) == 0
    if make_primary:
        for old in db.scalars(select(ProductImage).where(ProductImage.product_id == product.id, ProductImage.is_primary.is_(True))).all():
            old.is_primary = False
    img = ProductImage(product_id=product.id, file_id=file_id, alt_text=(alt_text or product.name)[:200], is_primary=make_primary)
    db.add(img)
    db.flush()
    write_audit(db, owner, "merch.image_attached", entity_type="product", entity_id=product.id, after={"image_id": str(img.id), "file_id": str(file_id)}, request_id=request_id, ip=ip)
    return img


def attach_model(db: Session, owner: User, product: Product, *, file_id: uuid.UUID, request_id: str | None = None, ip: str | None = None) -> ProductModel:
    f = db.get(FileObject, file_id)
    if f is None or f.purpose != "PRODUCT_MODEL" or f.status != "READY":
        raise unprocessable("INVALID_MODEL", "Upload a .glb model first (purpose PRODUCT_MODEL) and complete it.")
    now = utcnow()
    model = ProductModel(product_id=product.id, file_id=file_id, status="UPLOADED", uploaded_at=now)
    db.add(model)
    product.model_status = "UPLOADED"
    product.updated_at = now
    write_audit(db, owner, "merch.model_uploaded", entity_type="product", entity_id=product.id, after={"model_id": str(model.id), "file_id": str(file_id), "status": "UPLOADED"}, request_id=request_id, ip=ip)
    db.flush()
    return model


def review_model(db: Session, owner: User, product: Product, *, approve: bool, request_id: str | None = None, ip: str | None = None) -> ProductModel:
    model = db.scalar(select(ProductModel).where(ProductModel.product_id == product.id).order_by(ProductModel.uploaded_at.desc().nullslast()).limit(1))
    if model is None or model.file_id is None:
        raise conflict("NO_MODEL", "Upload a model before reviewing it.")
    now = utcnow()
    model.status = "APPROVED" if approve else "REJECTED"
    model.approved_at = now if approve else None
    model.approved_by = owner.id if approve else None
    product.model_status = model.status
    product.updated_at = now
    write_audit(db, owner, "merch.model_reviewed", entity_type="product", entity_id=product.id, after={"model_id": str(model.id), "status": model.status}, request_id=request_id, ip=ip)
    db.flush()
    return model


def get_product(db: Session, product_id: uuid.UUID) -> Product:
    p = db.get(Product, product_id)
    if p is None:
        raise not_found("Product not found.")
    return p


def get_variant(db: Session, variant_id: uuid.UUID) -> ProductVariant:
    v = db.get(ProductVariant, variant_id)
    if v is None:
        raise not_found("Variant not found.")
    return v


def get_order(db: Session, order_id: uuid.UUID) -> MerchOrder:
    o = db.get(MerchOrder, order_id)
    if o is None:
        raise not_found("Order not found.")
    return o


def order_public(db: Session, order: MerchOrder, *, member: User | None = None) -> dict[str, Any]:
    return order_out(order, _order_items(db, order.id), member)


def order_detail(db: Session, order: MerchOrder) -> dict[str, Any]:
    out = order_public(db, order)
    payment = db.get(Payment, order.payment_id) if order.payment_id else None
    if payment is not None:
        from ..serializers import payment_out

        out["payment"] = payment_out(payment)
    out["payment_status"] = "PAID" if order.payment_id and (payment is None or payment.status in ("CAPTURED", "REFUNDED", "PARTIALLY_REFUNDED")) else "UNPAID"
    return out
