"""ROYAL GYM — complete SQLAlchemy 2 typed model set.

Conventions:
- UUIDv7 primary keys generated in Python.
- timestamptz (UTC) timestamps; business dates are `date` in Asia/Kolkata.
- Money is numeric(12,2) INR, mapped to Decimal.
- Enum-like columns are varchar + CHECK constraints (native_enum=False).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .enums import *  # noqa: F403  (documentation reference)
from .ids import new_id

MONEY = Numeric(12, 2)


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)


def _enum(enum_cls: type, length: int = 32):
    from sqlalchemy import Enum as SAEnum

    return mapped_column(
        SAEnum(enum_cls, native_enum=False, length=length, create_constraint=True, validate_strings=False),
    )


def _ts(nullable: bool = False, default: bool = True):
    return mapped_column(
        DateTime(timezone=True),
        nullable=nullable,
        server_default=func.now() if default else None,
    )


# ---------------------------------------------------------------------------
# Identity & access
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _pk()
    role: Mapped[str] = _enum(Role)
    status: Mapped[str] = _enum(UserStatus, 16)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    username: Mapped[str | None] = mapped_column(String(64))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_enrolled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reauthenticated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_users_username", "username", unique=True),)


class MemberProfile(Base):
    __tablename__ = "member_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str | None] = mapped_column(String(254))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(80))
    emergency_contact: Mapped[str | None] = mapped_column(String(120))
    photo_file_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    leaderboard_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    leaderboard_name: Mapped[str | None] = mapped_column(String(40))
    progress_sharing: Mapped[str] = mapped_column(String(16), default="PRIVATE", server_default="PRIVATE")
    language: Mapped[str] = mapped_column(String(16), default="EN", server_default="EN")
    push_opt_in: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    whatsapp_opted_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sms_opt_in: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    email_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    quiet_hours_start: Mapped[int | None] = mapped_column(Integer)
    quiet_hours_end: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("progress_sharing IN ('PRIVATE','SUMMARY','PHOTOS')", name="ck_profile_sharing"),
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    audience: Mapped[str] = mapped_column(String(16))  # MEMBER | OWNER
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OtpChallenge(Base):
    __tablename__ = "otp_challenges"

    id: Mapped[uuid.UUID] = _pk()
    phone: Mapped[str] = mapped_column(String(20), index=True)
    full_name_hint: Mapped[str | None] = mapped_column(String(120))
    code_hash: Mapped[str] = mapped_column(String(255))
    ip: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class OwnerLoginChallenge(Base):
    __tablename__ = "owner_login_challenges"

    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    last_totp_step: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = _pk()
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    actor_role: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(64), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()


class FileObject(Base):
    __tablename__ = "file_objects"

    id: Mapped[uuid.UUID] = _pk()
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    purpose: Mapped[str] = mapped_column(String(32))
    bucket: Mapped[str] = mapped_column(String(64))
    object_key: Mapped[str] = mapped_column(String(300), unique=True)
    original_name: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), default="PENDING", server_default="PENDING")
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _ts()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = _pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    price: Mapped[Decimal] = mapped_column(MONEY)
    duration_days: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("price >= 0", name="ck_plan_price_nonneg"),
        CheckConstraint("duration_days > 0 AND duration_days <= 3660", name="ck_plan_duration"),
    )


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    plan_code: Mapped[str] = mapped_column(String(32))
    plan_name: Mapped[str] = mapped_column(String(80))
    price: Mapped[Decimal] = mapped_column(MONEY)
    duration_days: Mapped[int] = mapped_column(Integer)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = _enum(MembershipStatus)
    source: Mapped[str] = _enum(MembershipSource)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("ends_on >= starts_on", name="ck_membership_dates"),
        Index("ix_memberships_member_dates", "member_user_id", "starts_on", "ends_on"),
    )


class MembershipEvent(Base):
    __tablename__ = "membership_events"

    id: Mapped[uuid.UUID] = _pk()
    membership_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("memberships.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = _enum(MembershipEventType)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Billing
# ---------------------------------------------------------------------------


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = _enum(PaymentPurpose, 16)
    provider: Mapped[str] = _enum(PaymentProvider, 16)
    status: Mapped[str] = _enum(PaymentStatus, 24)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR")
    plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plans.id", ondelete="SET NULL"))
    membership_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("memberships.id", ondelete="SET NULL"))
    merch_order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    plan_code: Mapped[str | None] = mapped_column(String(32))
    plan_name: Mapped[str | None] = mapped_column(String(80))
    plan_duration_days: Mapped[int | None] = mapped_column(Integer)
    provider_order_id: Mapped[str | None] = mapped_column(String(120), index=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    method: Mapped[str | None] = mapped_column(String(24))
    signature_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (CheckConstraint("amount >= 0", name="ck_payment_amount"),)


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"

    id: Mapped[uuid.UUID] = _pk()
    provider: Mapped[str] = mapped_column(String(24))
    event_id: Mapped[str] = mapped_column(String(160), unique=True)
    event_type: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default="RECEIVED", server_default="RECEIVED")
    payload: Mapped[dict] = mapped_column(JSONB)
    received_at: Mapped[datetime] = _ts()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Refund(Base):
    __tablename__ = "refunds"

    id: Mapped[uuid.UUID] = _pk()
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = _enum(RefundStatus, 16)
    provider_refund_id: Mapped[str | None] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(Text)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (CheckConstraint("amount > 0", name="ck_refund_amount"),)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(120), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Attendance
# ---------------------------------------------------------------------------


class QrToken(Base):
    __tablename__ = "qr_tokens"

    id: Mapped[uuid.UUID] = _pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    short_code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Attendance(Base):
    __tablename__ = "attendance"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    business_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = _enum(AttendanceStatus, 16)
    method: Mapped[str] = _enum(AttendanceMethod, 16)
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    qr_token_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("qr_tokens.id", ondelete="SET NULL"))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("member_user_id", "business_date", name="uq_attendance_member_date"),)


class SelfReportPrompt(Base):
    __tablename__ = "attendance_self_report_prompts"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    business_date: Mapped[date] = mapped_column(Date)
    response: Mapped[str | None] = mapped_column(String(8))  # YES | NO
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("member_user_id", "business_date", name="uq_prompt_member_date"),)


class AttendanceDispute(Base):
    __tablename__ = "attendance_disputes"

    id: Mapped[uuid.UUID] = _pk()
    attendance_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attendance.id", ondelete="CASCADE"), index=True)
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="OPEN", server_default="OPEN")
    resolution_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------
# Support
# ---------------------------------------------------------------------------


class ProblemReport(Base):
    __tablename__ = "problem_reports"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = _enum(ReportCategory, 24)
    subject: Mapped[str] = mapped_column(String(140))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = _enum(ReportStatus, 16)
    priority: Mapped[str] = _enum(ReportPriority, 16)
    attachment_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("file_objects.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProblemReportEvent(Base):
    __tablename__ = "problem_report_events"

    id: Mapped[uuid.UUID] = _pk()
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("problem_reports.id", ondelete="CASCADE"), index=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(String(32))
    message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Commerce
# ---------------------------------------------------------------------------


class Product(Base):
    __tablename__ = "products"

    id: Mapped[uuid.UUID] = _pk()
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    model_status: Mapped[str] = mapped_column(String(16), default="MISSING", server_default="MISSING")
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class ProductVariant(Base):
    __tablename__ = "product_variants"

    id: Mapped[uuid.UUID] = _pk()
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    size: Mapped[str] = mapped_column(String(16))
    sku: Mapped[str] = mapped_column(String(60), unique=True)
    price: Mapped[Decimal] = mapped_column(MONEY)
    stock_on_hand: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    stock_reserved: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    __table_args__ = (
        CheckConstraint("stock_on_hand >= 0", name="ck_variant_on_hand"),
        CheckConstraint("stock_reserved >= 0", name="ck_variant_reserved"),
        CheckConstraint("stock_reserved <= stock_on_hand", name="ck_variant_reserved_le_on_hand"),
        CheckConstraint("price >= 0", name="ck_variant_price"),
        UniqueConstraint("product_id", "size", name="uq_variant_product_size"),
    )


class ProductImage(Base):
    __tablename__ = "product_images"

    id: Mapped[uuid.UUID] = _pk()
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("file_objects.id", ondelete="CASCADE"))
    alt_text: Mapped[str] = mapped_column(String(200))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ProductModel(Base):
    __tablename__ = "product_models"

    id: Mapped[uuid.UUID] = _pk()
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("file_objects.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), default="MISSING", server_default="MISSING")
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class MerchOrder(Base):
    __tablename__ = "merch_orders"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    order_number: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = _enum(OrderStatus, 20)
    total: Mapped[Decimal] = mapped_column(MONEY)
    payment_method: Mapped[str] = mapped_column(String(24), default="PAY_AT_PICKUP", server_default="PAY_AT_PICKUP")
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    pickup_code: Mapped[str] = mapped_column(String(12))
    reserved_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class MerchOrderItem(Base):
    __tablename__ = "merch_order_items"

    id: Mapped[uuid.UUID] = _pk()
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merch_orders.id", ondelete="CASCADE"), index=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_variants.id", ondelete="RESTRICT"))
    product_name: Mapped[str] = mapped_column(String(120))
    size: Mapped[str] = mapped_column(String(16))
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    quantity: Mapped[int] = mapped_column(Integer)

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_order_item_qty"),)


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[uuid.UUID] = _pk()
    variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("product_variants.id", ondelete="RESTRICT"), index=True)
    delta_on_hand: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    delta_reserved: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reason: Mapped[str] = _enum(StockReason, 16)
    reference_type: Mapped[str | None] = mapped_column(String(32))
    reference_id: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Training & progress
# ---------------------------------------------------------------------------


class ProgressEntry(Base):
    __tablename__ = "member_progress_entries"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    entry_date: Mapped[date] = mapped_column(Date)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    waist_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    chest_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    hips_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    arms_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    body_fat_pct: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("member_user_id", "entry_date", name="uq_progress_member_date"),)


class ProgressPhoto(Base):
    __tablename__ = "progress_photos"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("file_objects.id", ondelete="CASCADE"))
    pose: Mapped[str] = mapped_column(String(24), default="FRONT", server_default="FRONT")
    taken_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = _ts()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Exercise(Base):
    __tablename__ = "exercises"

    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(120), unique=True)
    muscle_group: Mapped[str] = mapped_column(String(40))
    equipment: Mapped[str | None] = mapped_column(String(80))
    instructions: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class WorkoutSplit(Base):
    __tablename__ = "workout_splits"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    days_per_week: Mapped[int] = mapped_column(Integer)
    available_days: Mapped[list] = mapped_column(JSONB, default=list)
    rules_note: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _ts()


class WorkoutPlanItem(Base):
    __tablename__ = "workout_plan_items"

    id: Mapped[uuid.UUID] = _pk()
    split_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workout_splits.id", ondelete="CASCADE"), index=True)
    day_of_week: Mapped[int] = mapped_column(Integer)  # 0=Mon .. 6=Sun
    focus: Mapped[str] = mapped_column(String(60))
    exercise_name: Mapped[str] = mapped_column(String(120))
    muscle_group: Mapped[str] = mapped_column(String(40))
    sets: Mapped[int] = mapped_column(Integer, default=3)
    reps: Mapped[str] = mapped_column(String(20), default="10-12")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (CheckConstraint("day_of_week BETWEEN 0 AND 6", name="ck_plan_day"),)


class WorkoutSession(Base):
    __tablename__ = "workout_sessions"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    split_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workout_splits.id", ondelete="SET NULL"))
    planned_date: Mapped[date] = mapped_column(Date, index=True)
    focus: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = _enum(WorkoutSessionStatus, 16)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Engagement
# ---------------------------------------------------------------------------


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[uuid.UUID] = _pk()
    text_en: Mapped[str] = mapped_column(Text)
    text_hi: Mapped[str | None] = mapped_column(Text)
    text_mr: Mapped[str | None] = mapped_column(Text)
    text_hinglish: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(String(120))
    source: Mapped[str | None] = mapped_column(String(200))
    license: Mapped[str | None] = mapped_column(String(120))
    image_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("file_objects.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class Announcement(Base):
    __tablename__ = "announcements"

    id: Mapped[uuid.UUID] = _pk()
    title: Mapped[str] = mapped_column(String(140))
    body: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(String(16), default="MEMBER", server_default="MEMBER")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(48))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(200))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()


class NotificationDevice(Base):
    __tablename__ = "notification_devices"

    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    token_enc: Mapped[str] = mapped_column(Text)
    platform: Mapped[str] = mapped_column(String(24), default="WEB", server_default="WEB")
    created_at: Mapped[datetime] = _ts()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------------------
# Assistant
# ---------------------------------------------------------------------------


class KnowledgeArticle(Base):
    __tablename__ = "knowledge_articles"

    id: Mapped[uuid.UUID] = _pk()
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(48), default="FAQ", server_default="FAQ")
    language: Mapped[str] = mapped_column(String(8), default="EN", server_default="EN")
    body: Mapped[str] = mapped_column(Text)
    published: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class AssistantConversation(Base):
    __tablename__ = "assistant_conversations"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class AssistantMessage(Base):
    __tablename__ = "assistant_messages"

    id: Mapped[uuid.UUID] = _pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Forecasting
# ---------------------------------------------------------------------------


class CrowdModel(Base):
    __tablename__ = "crowd_models"

    id: Mapped[uuid.UUID] = _pk()
    version: Mapped[str] = mapped_column(String(40), unique=True)
    algorithm: Mapped[str] = mapped_column(String(48))
    trained_at: Mapped[datetime] = _ts()
    training_start: Mapped[date] = mapped_column(Date)
    training_end: Mapped[date] = mapped_column(Date)
    sample_count: Mapped[int] = mapped_column(Integer)
    mae: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    rmse: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    baseline_mae: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    metrics: Mapped[dict | None] = mapped_column(JSONB)


class CrowdPrediction(Base):
    __tablename__ = "crowd_predictions"

    id: Mapped[uuid.UUID] = _pk()
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("crowd_models.id", ondelete="CASCADE"), index=True)
    target_date: Mapped[date] = mapped_column(Date, index=True)
    hour: Mapped[int] = mapped_column(Integer)
    predicted: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    lower: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    upper: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("hour BETWEEN 0 AND 23", name="ck_prediction_hour"),
        UniqueConstraint("model_id", "target_date", "hour", name="uq_prediction_model_date_hour"),
    )


# ---------------------------------------------------------------------------
# Emergency alerts
# ---------------------------------------------------------------------------


class EmergencyAlert(Base):
    __tablename__ = "emergency_alerts"

    id: Mapped[uuid.UUID] = _pk()
    title: Mapped[str] = mapped_column(String(140))
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = _enum(AlertSeverity, 16)
    audience: Mapped[str] = mapped_column(String(24))
    channels: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = _enum(AlertStatus, 16)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class EmergencyAlertDelivery(Base):
    __tablename__ = "emergency_alert_deliveries"

    id: Mapped[uuid.UUID] = _pk()
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("emergency_alerts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = _enum(DeliveryStatus, 16)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    provider_ref: Mapped[str | None] = mapped_column(String(200), index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("alert_id", "user_id", "channel", name="uq_alert_delivery"),)


# ---------------------------------------------------------------------------
# Platform
# ---------------------------------------------------------------------------


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id: Mapped[uuid.UUID] = _pk()
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = _enum(OutboxStatus, 16)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    available_at: Mapped[datetime] = _ts()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = _ts()
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class DataRequest(Base):
    __tablename__ = "data_requests"

    id: Mapped[uuid.UUID] = _pk()
    member_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = _enum(DataRequestType, 16)
    details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = _enum(DataRequestStatus, 16)
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()
