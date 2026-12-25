"""Domain enumerations. Stored as varchar + CHECK constraints (no PostgreSQL enum types)."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    MEMBER = "MEMBER"
    TRAINER = "TRAINER"
    OWNER = "OWNER"
    SUPER_ADMIN = "SUPER_ADMIN"


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    ANONYMIZED = "ANONYMIZED"


class Audience(StrEnum):
    MEMBER = "MEMBER"
    OWNER = "OWNER"


class MembershipStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class MembershipSource(StrEnum):
    ONLINE_PAYMENT = "ONLINE_PAYMENT"
    OFFLINE_PAYMENT = "OFFLINE_PAYMENT"
    EXTENSION = "EXTENSION"
    MANUAL = "MANUAL"
    MIGRATION = "MIGRATION"


class MembershipEventType(StrEnum):
    ACTIVATED = "ACTIVATED"
    RENEWED = "RENEWED"
    EXTENDED = "EXTENDED"
    SUSPENDED = "SUSPENDED"
    RESUMED = "RESUMED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    CORRECTED = "CORRECTED"


class PaymentPurpose(StrEnum):
    MEMBERSHIP = "MEMBERSHIP"
    MERCHANDISE = "MERCHANDISE"


class PaymentProvider(StrEnum):
    RAZORPAY = "RAZORPAY"
    OFFLINE = "OFFLINE"
    SIMULATOR = "SIMULATOR"


class PaymentMethod(StrEnum):
    UPI = "UPI"
    CARD = "CARD"
    NETBANKING = "NETBANKING"
    WALLET = "WALLET"
    CASH = "CASH"
    OTHER = "OTHER"


class PaymentStatus(StrEnum):
    CREATED = "CREATED"
    PENDING = "PENDING"
    AUTHORIZED = "AUTHORIZED"
    CAPTURED = "CAPTURED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REFUNDED = "REFUNDED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"


class RefundStatus(StrEnum):
    REQUESTED = "REQUESTED"
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"


class AttendanceStatus(StrEnum):
    VERIFIED = "VERIFIED"
    SELF_REPORTED = "SELF_REPORTED"
    PENDING = "PENDING"
    REJECTED = "REJECTED"


class AttendanceMethod(StrEnum):
    QR = "QR"
    MANUAL = "MANUAL"
    SELF_REPORT = "SELF_REPORT"


class ReportCategory(StrEnum):
    EQUIPMENT = "EQUIPMENT"
    TRAINER_BEHAVIOUR = "TRAINER_BEHAVIOUR"
    HYGIENE = "HYGIENE"
    FACILITY = "FACILITY"
    OTHER = "OTHER"


class ReportStatus(StrEnum):
    OPEN = "OPEN"
    IN_REVIEW = "IN_REVIEW"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class ReportPriority(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class OrderStatus(StrEnum):
    RESERVED = "RESERVED"
    CONFIRMED = "CONFIRMED"
    READY_FOR_PICKUP = "READY_FOR_PICKUP"
    FULFILLED = "FULFILLED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class StockReason(StrEnum):
    RESERVATION = "RESERVATION"
    RELEASE = "RELEASE"
    SALE = "SALE"
    RESTOCK = "RESTOCK"
    ADJUSTMENT = "ADJUSTMENT"
    RETURN = "RETURN"


class ProgressSharing(StrEnum):
    PRIVATE = "PRIVATE"
    SUMMARY = "SUMMARY"
    PHOTOS = "PHOTOS"


class FilePurpose(StrEnum):
    MEMBER_PHOTO = "MEMBER_PHOTO"
    PROGRESS_PHOTO = "PROGRESS_PHOTO"
    REPORT_ATTACHMENT = "REPORT_ATTACHMENT"
    RECEIPT = "RECEIPT"
    PRODUCT_IMAGE = "PRODUCT_IMAGE"
    PRODUCT_MODEL = "PRODUCT_MODEL"
    QUOTE_IMAGE = "QUOTE_IMAGE"
    EXPORT = "EXPORT"
    BRAND_DERIVATIVE = "BRAND_DERIVATIVE"


class FileStatus(StrEnum):
    PENDING = "PENDING"
    READY = "READY"
    DELETED = "DELETED"


class ModelStatus(StrEnum):
    MISSING = "MISSING"
    UPLOADED = "UPLOADED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class NotificationChannel(StrEnum):
    IN_APP = "IN_APP"
    PUSH = "PUSH"
    WHATSAPP = "WHATSAPP"
    SMS = "SMS"
    EMAIL = "EMAIL"


class DeliveryStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class WorkoutSessionStatus(StrEnum):
    PLANNED = "PLANNED"
    COMPLETED = "COMPLETED"
    MISSED = "MISSED"
    RESCHEDULED = "RESCHEDULED"


class AlertSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertStatus(StrEnum):
    QUEUED = "QUEUED"
    SENDING = "SENDING"
    SENT = "SENT"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class OutboxStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"
    DEAD = "DEAD"


class DataRequestType(StrEnum):
    ACCESS = "ACCESS"
    CORRECTION = "CORRECTION"
    ERASURE = "ERASURE"


class DataRequestStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
