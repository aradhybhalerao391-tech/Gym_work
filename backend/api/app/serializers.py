"""JSON serializers. All money values are decimal strings; dates/times are ISO strings.

Datetime fields are serialized as UTC ISO (`Z`-compatible offset); the frontends
format in Asia/Kolkata with Intl. Date-only fields stay `YYYY-MM-DD`.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from rg_db.models import (
    Announcement,
    AssistantMessage,
    Attendance,
    AuditLog,
    CrowdModel,
    CrowdPrediction,
    DataRequest,
    EmergencyAlert,
    EmergencyAlertDelivery,
    FileObject,
    KnowledgeArticle,
    MemberProfile,
    Membership,
    MembershipEvent,
    MerchOrder,
    MerchOrderItem,
    Notification,
    Payment,
    Plan,
    ProblemReport,
    ProblemReportEvent,
    ProductImage,
    ProductVariant,
    ProgressEntry,
    ProgressPhoto,
    Quote,
    Refund,
    User,
    WorkoutPlanItem,
    WorkoutSession,
    WorkoutSplit,
)

from .deps import AuthContext
from .timeutil import ensure_utc, ist_today, utcnow


def s(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, datetime):
        return ensure_utc(value).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    return value


def dt(value: datetime | None) -> str | None:
    return s(value) if value is not None else None


def user_public(user: User) -> dict[str, Any]:
    return {
        "id": s(user.id),
        "role": user.role,
        "full_name": user.full_name,
        "phone": user.phone,
        "email": user.email,
        "username": user.username,
        "must_change_password": bool(user.must_change_password),
        "created_at": dt(user.created_at),
    }


def plan_out(plan: Plan) -> dict[str, Any]:
    return {
        "id": s(plan.id),
        "code": plan.code,
        "name": plan.name,
        "price": s(plan.price),
        "duration_days": plan.duration_days,
        "active": plan.active,
        "sort_order": plan.sort_order,
    }


def membership_out(m: Membership, *, today: date | None = None) -> dict[str, Any]:
    today = today or ist_today()
    days_remaining = max((m.ends_on - today).days + 1, 0) if m.status in ("ACTIVE", "SCHEDULED", "SUSPENDED") else 0
    return {
        "id": s(m.id),
        "member_user_id": s(m.member_user_id),
        "plan_id": s(m.plan_id),
        "plan_code": m.plan_code,
        "plan_name": m.plan_name,
        "price": s(m.price),
        "duration_days": m.duration_days,
        "starts_on": s(m.starts_on),
        "ends_on": s(m.ends_on),
        "status": m.status,
        "source": m.source,
        "days_remaining": days_remaining,
        "created_at": dt(m.created_at),
        "updated_at": dt(m.updated_at),
    }


def membership_event_out(e: MembershipEvent) -> dict[str, Any]:
    return {
        "id": s(e.id),
        "membership_id": s(e.membership_id),
        "type": e.type,
        "actor_user_id": s(e.actor_user_id) if e.actor_user_id else None,
        "note": e.note,
        "created_at": dt(e.created_at),
    }


def payment_out(p: Payment, *, refunded: Decimal | None = None) -> dict[str, Any]:
    refunded_total = refunded or Decimal("0")
    return {
        "id": s(p.id),
        "member_user_id": s(p.member_user_id),
        "purpose": p.purpose,
        "provider": p.provider,
        "status": p.status,
        "amount": s(p.amount),
        "refunded_amount": s(refunded_total),
        "refundable_amount": s(max(Decimal(p.amount) - refunded_total, Decimal("0"))),
        "currency": p.currency,
        "membership_id": s(p.membership_id) if p.membership_id else None,
        "plan_id": s(p.plan_id) if p.plan_id else None,
        "plan_code": p.plan_code,
        "plan_name": p.plan_name,
        "plan_duration_days": p.plan_duration_days,
        "provider_order_id": p.provider_order_id,
        "provider_payment_id": p.provider_payment_id,
        "method": p.method,
        "signature_verified": p.signature_verified,
        "simulated": p.simulated,
        "notes": p.notes,
        "created_at": dt(p.created_at),
        "captured_at": dt(p.captured_at),
        "failed_at": dt(p.failed_at),
    }


def refund_out(r: Refund) -> dict[str, Any]:
    return {
        "id": s(r.id),
        "payment_id": s(r.payment_id),
        "amount": s(r.amount),
        "status": r.status,
        "provider_refund_id": r.provider_refund_id,
        "reason": r.reason,
        "created_at": dt(r.created_at),
        "processed_at": dt(r.processed_at),
    }


def attendance_out(a: Attendance, member: User | None = None) -> dict[str, Any]:
    out = {
        "id": s(a.id),
        "member_user_id": s(a.member_user_id),
        "business_date": s(a.business_date),
        "status": a.status,
        "method": a.method,
        "checked_in_at": dt(a.checked_in_at),
        "verified": a.status == "VERIFIED",
        "notes": a.notes,
        "created_at": dt(a.created_at),
    }
    if member is not None:
        out["member"] = {"id": s(member.id), "full_name": member.full_name, "phone": member.phone}
    return out


def report_event_out(e: ProblemReportEvent) -> dict[str, Any]:
    return {
        "id": s(e.id),
        "type": e.type,
        "message": e.message,
        "actor_user_id": s(e.actor_user_id) if e.actor_user_id else None,
        "created_at": dt(e.created_at),
    }


def report_out(r: ProblemReport, member: User | None = None, events: list[ProblemReportEvent] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": s(r.id),
        "member_user_id": s(r.member_user_id),
        "category": r.category,
        "subject": r.subject,
        "description": r.description,
        "status": r.status,
        "priority": r.priority,
        "has_attachment": r.attachment_file_id is not None,
        "attachment_file_id": s(r.attachment_file_id) if r.attachment_file_id else None,
        "created_at": dt(r.created_at),
        "updated_at": dt(r.updated_at),
        "resolved_at": dt(r.resolved_at),
    }
    if member is not None:
        out["member"] = {"id": s(member.id), "full_name": member.full_name, "phone": member.phone}
    if events is not None:
        out["events"] = [report_event_out(e) for e in events]
    return out


def product_variant_out(v: ProductVariant) -> dict[str, Any]:
    available = max(v.stock_on_hand - v.stock_reserved, 0)
    return {
        "id": s(v.id),
        "product_id": s(v.product_id),
        "size": v.size,
        "sku": v.sku,
        "price": s(v.price),
        "stock_on_hand": v.stock_on_hand,
        "stock_reserved": v.stock_reserved,
        "available": available,
        "active": v.active,
    }


def product_image_out(img: ProductImage, url_builder) -> dict[str, Any]:
    return {"id": s(img.id), "file_id": s(img.file_id), "alt_text": img.alt_text, "is_primary": img.is_primary, "url": url_builder(img)}


def order_item_out(i: MerchOrderItem) -> dict[str, Any]:
    return {
        "id": s(i.id),
        "variant_id": s(i.variant_id),
        "product_name": i.product_name,
        "size": i.size,
        "unit_price": s(i.unit_price),
        "quantity": i.quantity,
    }


def order_out(o: MerchOrder, items: list[MerchOrderItem], member: User | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": s(o.id),
        "member_user_id": s(o.member_user_id),
        "order_number": o.order_number,
        "status": o.status,
        "total": s(o.total),
        "payment_method": o.payment_method,
        "payment_id": s(o.payment_id) if o.payment_id else None,
        "paid": o.payment_id is not None,
        "pickup_code": o.pickup_code,
        "reserved_until": dt(o.reserved_until),
        "notes": o.notes,
        "items": [order_item_out(i) for i in items],
        "created_at": dt(o.created_at),
        "updated_at": dt(o.updated_at),
    }
    if member is not None:
        out["member"] = {"id": s(member.id), "full_name": member.full_name, "phone": member.phone}
    return out


def progress_entry_out(e: ProgressEntry) -> dict[str, Any]:
    return {
        "id": s(e.id),
        "entry_date": s(e.entry_date),
        "weight_kg": s(e.weight_kg) if e.weight_kg is not None else None,
        "waist_cm": s(e.waist_cm) if e.waist_cm is not None else None,
        "chest_cm": s(e.chest_cm) if e.chest_cm is not None else None,
        "hips_cm": s(e.hips_cm) if e.hips_cm is not None else None,
        "arms_cm": s(e.arms_cm) if e.arms_cm is not None else None,
        "body_fat_pct": s(e.body_fat_pct) if e.body_fat_pct is not None else None,
        "notes": e.notes,
    }


def progress_photo_out(p: ProgressPhoto, file: FileObject | None, url: str | None) -> dict[str, Any]:
    return {
        "id": s(p.id),
        "file_id": s(p.file_id),
        "pose": p.pose,
        "taken_on": s(p.taken_on),
        "url": url,
        "created_at": dt(p.created_at),
    }


def split_item_out(i: WorkoutPlanItem) -> dict[str, Any]:
    return {
        "id": s(i.id),
        "day_of_week": i.day_of_week,
        "focus": i.focus,
        "exercise_name": i.exercise_name,
        "muscle_group": i.muscle_group,
        "sets": i.sets,
        "reps": i.reps,
        "sort_order": i.sort_order,
    }


def split_out(sp: WorkoutSplit, items: list[WorkoutPlanItem]) -> dict[str, Any]:
    return {
        "id": s(sp.id),
        "name": sp.name,
        "days_per_week": sp.days_per_week,
        "available_days": sp.available_days,
        "rules_note": sp.rules_note,
        "active": sp.active,
        "created_at": dt(sp.created_at),
        "items": [split_item_out(i) for i in items],
    }


def session_out(ws: WorkoutSession) -> dict[str, Any]:
    return {
        "id": s(ws.id),
        "split_id": s(ws.split_id) if ws.split_id else None,
        "planned_date": s(ws.planned_date),
        "focus": ws.focus,
        "status": ws.status,
        "completed_at": dt(ws.completed_at),
        "notes": ws.notes,
    }


def quote_out(q: Quote, *, language: str = "EN", image_url: str | None = None) -> dict[str, Any]:
    lang = (language or "EN").upper()
    mapping = {"EN": q.text_en, "HI": q.text_hi, "MR": q.text_mr, "HINGLISH": q.text_hinglish}
    text = mapping.get(lang) or q.text_en
    return {
        "id": s(q.id),
        "text": text,
        "language_used": lang if mapping.get(lang) else "EN",
        "texts": {
            "EN": q.text_en,
            "HI": q.text_hi,
            "MR": q.text_mr,
            "HINGLISH": q.text_hinglish,
        },
        "author": q.author,
        "source": q.source,
        "license": q.license,
        "image_url": image_url,
        "active": q.active,
        "publish_at": dt(q.publish_at),
        "created_at": dt(q.created_at),
    }


def notification_out(n: Notification) -> dict[str, Any]:
    return {
        "id": s(n.id),
        "type": n.type,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "read": n.read_at is not None,
        "read_at": dt(n.read_at),
        "created_at": dt(n.created_at),
    }


def announcement_out(a: Announcement) -> dict[str, Any]:
    return {"id": s(a.id), "title": a.title, "body": a.body, "audience": a.audience, "active": a.active, "expires_at": dt(a.expires_at), "created_at": dt(a.created_at)}


def article_out(a: KnowledgeArticle) -> dict[str, Any]:
    return {
        "id": s(a.id),
        "slug": a.slug,
        "title": a.title,
        "category": a.category,
        "language": a.language,
        "body": a.body,
        "published": a.published,
        "updated_at": dt(a.updated_at),
    }


def assistant_message_out(m: AssistantMessage) -> dict[str, Any]:
    return {
        "id": s(m.id),
        "role": m.role,
        "content": m.content,
        "citations": m.citations or [],
        "automated": m.role == "ASSISTANT",
        "created_at": dt(m.created_at),
    }


def audit_out(a: AuditLog) -> dict[str, Any]:
    return {
        "id": s(a.id),
        "actor_user_id": s(a.actor_user_id) if a.actor_user_id else None,
        "actor_role": a.actor_role,
        "action": a.action,
        "entity_type": a.entity_type,
        "entity_id": a.entity_id,
        "reason": a.reason,
        "before": a.before,
        "after": a.after,
        "request_id": a.request_id,
        "created_at": dt(a.created_at),
    }


def model_out(m: CrowdModel) -> dict[str, Any]:
    return {
        "id": s(m.id),
        "version": m.version,
        "algorithm": m.algorithm,
        "trained_at": dt(m.trained_at),
        "training_start": s(m.training_start),
        "training_end": s(m.training_end),
        "sample_count": m.sample_count,
        "mae": s(m.mae),
        "rmse": s(m.rmse),
        "baseline_mae": s(m.baseline_mae),
        "active": m.active,
        "metrics": m.metrics,
    }


def prediction_out(p: CrowdPrediction) -> dict[str, Any]:
    return {"hour": p.hour, "predicted": s(p.predicted), "lower": s(p.lower) if p.lower is not None else None, "upper": s(p.upper) if p.upper is not None else None}


def alert_out(a: EmergencyAlert, counts: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "id": s(a.id),
        "title": a.title,
        "message": a.message,
        "severity": a.severity,
        "audience": a.audience,
        "channels": a.channels,
        "status": a.status,
        "counts": counts or {},
        "created_at": dt(a.created_at),
        "updated_at": dt(a.updated_at),
    }


def delivery_out(d: EmergencyAlertDelivery, user: User | None = None) -> dict[str, Any]:
    out = {
        "id": s(d.id),
        "alert_id": s(d.alert_id),
        "user_id": s(d.user_id),
        "channel": d.channel,
        "status": d.status,
        "attempts": d.attempts,
        "error": d.error,
        "provider_ref": d.provider_ref,
        "sent_at": dt(d.sent_at),
    }
    if user is not None:
        out["member_name"] = user.full_name
    return out


def data_request_out(r: DataRequest) -> dict[str, Any]:
    return {
        "id": s(r.id),
        "member_user_id": s(r.member_user_id),
        "type": r.type,
        "details": r.details,
        "status": r.status,
        "resolution_notes": r.resolution_notes,
        "created_at": dt(r.created_at),
        "updated_at": dt(r.updated_at),
    }


def profile_out(user: User, profile: MemberProfile) -> dict[str, Any]:
    return {
        "id": s(user.id),
        "full_name": user.full_name,
        "phone": user.phone,
        "email": profile.email or user.email,
        "date_of_birth": s(profile.date_of_birth) if profile.date_of_birth else None,
        "gender": profile.gender,
        "address": profile.address,
        "city": profile.city,
        "emergency_contact": profile.emergency_contact,
        "photo_file_id": s(profile.photo_file_id) if profile.photo_file_id else None,
        "leaderboard_opt_in": profile.leaderboard_opt_in,
        "leaderboard_name": profile.leaderboard_name,
        "progress_sharing": profile.progress_sharing,
        "language": profile.language,
        "push_opt_in": profile.push_opt_in,
        "whatsapp_opt_in": profile.whatsapp_opt_in,
        "sms_opt_in": profile.sms_opt_in,
        "email_opt_in": profile.email_opt_in,
        "quiet_hours_start": profile.quiet_hours_start,
        "quiet_hours_end": profile.quiet_hours_end,
        "joined_at": dt(user.created_at),
    }


def auth_context_out(ctx: AuthContext) -> dict[str, Any]:
    from datetime import timedelta

    data: dict[str, Any] = {
        "user": user_public(ctx.user),
        "audience": ctx.audience,
        "session_id": s(ctx.session.id),
        "expires_at": dt(ctx.session.expires_at),
        "must_change_password": bool(ctx.user.must_change_password),
    }
    if ctx.audience == "OWNER":
        last = ctx.user.reauthenticated_at
        # Matches the default reauth_window_minutes setting (10 minutes).
        valid = bool(last is not None and ensure_utc(last) + timedelta(minutes=10) >= utcnow())
        data["reauthenticated_at"] = dt(last)
        data["reauth_valid"] = valid
    return data
