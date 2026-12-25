"""Owner dashboard summary and range-bound analytics computed only from real rows."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from rg_db.models import (
    Attendance,
    AuditLog,
    Membership,
    MembershipEvent,
    MerchOrder,
    MerchOrderItem,
    Payment,
    ProblemReport,
    Refund,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import unprocessable
from ..timeutil import ist_day_bounds_utc, ist_today, to_ist, utcnow
from . import reports as report_service


def _f(value: Any) -> float:
    return float(value or 0)


def _dec(value: Any) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


def parse_range(range_: str | None, date_from: date | None, date_to: date | None, *, today: date | None = None) -> tuple[date, date, str]:
    today = today or ist_today()
    mode = (range_ or "30d").lower()
    if mode == "custom":
        if date_from is None or date_to is None:
            raise unprocessable("INVALID_RANGE", "Custom range requires both from and to dates.")
        start, end = date_from, date_to
        if start > end:
            raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
        if (end - start).days > 366:
            raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 366 days.")
        return start, end, mode
    if mode == "7d":
        start = today - timedelta(days=6)
    elif mode == "30d":
        start = today - timedelta(days=29)
    elif mode == "90d":
        start = today - timedelta(days=89)
    elif mode == "month":
        start = today.replace(day=1)
    else:
        raise unprocessable("INVALID_RANGE", "range must be 7d, 30d, 90d, month or custom.")
    if date_from:
        start = date_from
    end = date_to or today
    if start > end:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (end - start).days > 366:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 366 days.")
    return start, end, mode


def range_utc(start: date, end: date) -> tuple[datetime, datetime]:
    s, _ = ist_day_bounds_utc(start)
    _, e = ist_day_bounds_utc(end)
    return s, e


def _active_member_ids(db: Session, today: date) -> set:
    return set(
        db.scalars(
            select(Membership.member_user_id).where(
                Membership.status == "ACTIVE", Membership.starts_on <= today, Membership.ends_on >= today
            )
        ).all()
    )


def _suspended_member_ids(db: Session, today: date) -> set:
    return set(
        db.scalars(
            select(Membership.member_user_id).where(
                Membership.status == "SUSPENDED", Membership.starts_on <= today, Membership.ends_on >= today
            )
        ).all()
    )


def _recent_audit(db: Session, limit: int = 10) -> list[dict[str, Any]]:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id}
    actors = {}
    if actor_ids:
        actors = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(actor_ids))).all()}
    return [
        {
            "id": str(r.id),
            "action": r.action,
            "actor_name": actors.get(r.actor_user_id) if r.actor_user_id else "System",
            "actor_role": r.actor_role,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "reason": r.reason,
            "created_at": r.created_at.isoformat().replace("+00:00", "Z") if r.created_at else None,
        }
        for r in rows
    ]


def dashboard_summary(db: Session) -> dict[str, Any]:
    today = ist_today()
    now = utcnow()
    day_start, day_end = ist_day_bounds_utc(today)
    month_start = today.replace(day=1)
    m_start, m_end = range_utc(month_start, today)

    total_members = int(db.scalar(select(func.count()).select_from(User).where(User.role == "MEMBER", User.status != "ANONYMIZED")) or 0)
    active_ids = _active_member_ids(db, today)
    suspended_ids = _suspended_member_ids(db, today)
    scheduled_ids = set(
        db.scalars(select(Membership.member_user_id).where(Membership.status == "SCHEDULED", Membership.starts_on > today)).all()
    ) - active_ids
    expired_ids = set(db.scalars(select(Membership.member_user_id).where(Membership.status == "EXPIRED", Membership.ends_on < today)).all()) - active_ids - suspended_ids
    expiring_7d = int(
        db.scalar(
            select(func.count()).select_from(Membership).where(
                Membership.status == "ACTIVE", Membership.ends_on >= today, Membership.ends_on <= today + timedelta(days=7)
            )
        )
        or 0
    )

    att_today = db.execute(
        select(Attendance.status, func.count()).where(Attendance.business_date == today).group_by(Attendance.status)
    ).all()
    att_counts = {s: int(c) for s, c in att_today}
    occupancy = int(
        db.scalar(
            select(func.count()).select_from(Attendance).where(
                Attendance.business_date == today, Attendance.status == "VERIFIED", Attendance.checked_in_at >= now - timedelta(minutes=90)
            )
        )
        or 0
    )

    captured = Decimal(
        db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.captured_at >= m_start,
                Payment.captured_at < m_end,
                Payment.status.in_(("CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED")),
            )
        )
        or 0
    )
    refunds = Decimal(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount), 0)).where(
                Refund.status == "PROCESSED", Refund.processed_at >= m_start, Refund.processed_at < m_end
            )
        )
        or 0
    )
    pending_payments = int(db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "PENDING")) or 0)
    failed_payments = int(db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "FAILED")) or 0)
    unreconciled = int(
        db.scalar(select(func.count()).select_from(Payment).where(Payment.provider == "RAZORPAY", Payment.status.in_(("CREATED", "PENDING")))) or 0
    )
    open_reports = int(db.scalar(select(func.count()).select_from(ProblemReport).where(ProblemReport.status.in_(("OPEN", "IN_REVIEW")))) or 0)
    new_reports = int(db.scalar(select(func.count()).select_from(ProblemReport).where(ProblemReport.created_at >= day_start, ProblemReport.created_at < day_end)) or 0)
    pending_orders = int(
        db.scalar(select(func.count()).select_from(MerchOrder).where(MerchOrder.status.in_(("RESERVED", "CONFIRMED", "READY_FOR_PICKUP")))) or 0
    )

    return {
        "business_date": today.isoformat(),
        "members": {
            "total": total_members,
            "active": len(active_ids),
            "expired": len(expired_ids),
            "suspended": len(suspended_ids),
            "scheduled": len(scheduled_ids),
            "expiring_7d": expiring_7d,
        },
        "attendance": {
            "today_verified": att_counts.get("VERIFIED", 0),
            "today_self_reported": att_counts.get("SELF_REPORTED", 0),
            "current_occupancy_estimate": occupancy,
            "occupancy_note": "Verified check-ins in the last 90 minutes — an estimate, not a sensor count.",
        },
        "revenue": {"month_captured_inr": _dec(captured), "month_refunds_inr": _dec(refunds), "month_net_inr": _dec(captured - refunds)},
        "payments": {"pending": pending_payments, "failed": failed_payments, "unreconciled": unreconciled},
        "reports": {"open": open_reports, "new_today": new_reports},
        "merch": {"pending_orders": pending_orders},
        "recent_activity": _recent_audit(db, 8),
        "generated_at": now.isoformat().replace("+00:00", "Z"),
    }


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


def attendance_analytics(db: Session, start: date, end: date) -> dict[str, Any]:
    rows = list(
        db.scalars(select(Attendance).where(Attendance.business_date >= start, Attendance.business_date <= end).order_by(Attendance.business_date)).all()
    )
    by_status: dict[str, int] = {"VERIFIED": 0, "SELF_REPORTED": 0, "PENDING": 0, "REJECTED": 0}
    by_method: dict[str, int] = {}
    by_day: dict[str, dict[str, int]] = {}
    by_hour: dict[int, int] = {}
    for a in rows:
        by_status[a.status] = by_status.get(a.status, 0) + 1
        by_method[a.method] = by_method.get(a.method, 0) + 1
        d = by_day.setdefault(a.business_date.isoformat(), {"verified": 0, "self_reported": 0, "total": 0})
        d["total"] += 1
        if a.status == "VERIFIED":
            d["verified"] += 1
            if a.checked_in_at is not None:
                h = to_ist(a.checked_in_at).hour
                by_hour[h] = by_hour.get(h, 0) + 1
        elif a.status == "SELF_REPORTED":
            d["self_reported"] += 1
    verified = by_status["VERIFIED"]
    self_reported = by_status["SELF_REPORTED"]
    denom = verified + self_reported
    peak = sorted(by_hour.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "total": len(rows),
        "verified": verified,
        "self_reported": self_reported,
        "pending": by_status.get("PENDING", 0),
        "rejected": by_status.get("REJECTED", 0),
        "verified_share": round(verified / denom, 4) if denom else None,
        "by_day": [{"date": k, **v} for k, v in sorted(by_day.items())],
        "by_hour": [{"hour": h, "verified": by_hour.get(h, 0)} for h in range(5, 23)],
        "peak_hours": [{"hour": h, "verified": c} for h, c in peak],
        "by_method": by_method,
        "empty": len(rows) == 0,
        "note": "Self-reported entries are never counted as verified attendance.",
    }


def revenue_analytics(db: Session, start: date, end: date) -> dict[str, Any]:
    s_utc, e_utc = range_utc(start, end)
    payments = list(
        db.scalars(
            select(Payment).where(
                Payment.captured_at >= s_utc,
                Payment.captured_at < e_utc,
                Payment.status.in_(("CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED")),
            )
        ).all()
    )
    total = sum((Decimal(p.amount) for p in payments), Decimal("0"))
    by_day: dict[str, Decimal] = {}
    plan_mix: dict[str, dict[str, Any]] = {}
    provider_split = {"offline": Decimal("0"), "online": Decimal("0"), "simulated": Decimal("0")}
    for p in payments:
        day = to_ist(p.captured_at).date().isoformat()
        by_day[day] = by_day.get(day, Decimal("0")) + Decimal(p.amount)
        if p.provider == "OFFLINE":
            provider_split["offline"] += Decimal(p.amount)
        elif p.simulated or p.provider == "SIMULATOR":
            provider_split["simulated"] += Decimal(p.amount)
        else:
            provider_split["online"] += Decimal(p.amount)
        key = p.plan_code or p.purpose
        entry = plan_mix.setdefault(key, {"plan_code": key, "plan_name": p.plan_name or p.purpose.title(), "count": 0, "amount": Decimal("0")})
        entry["count"] += 1
        entry["amount"] += Decimal(p.amount)
    refunds = list(
        db.scalars(select(Refund).where(Refund.status == "PROCESSED", Refund.processed_at >= s_utc, Refund.processed_at < e_utc)).all()
    )
    refund_total = sum((Decimal(r.amount) for r in refunds), Decimal("0"))
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "captured_inr": _dec(total),
        "refunds_inr": _dec(refund_total),
        "net_inr": _dec(total - refund_total),
        "payments_count": len(payments),
        "simulated_payments_count": sum(1 for p in payments if p.simulated),
        "by_day": [{"date": k, "amount": _dec(v)} for k, v in sorted(by_day.items())],
        "plan_mix": [{**v, "amount": _dec(v["amount"])} for v in sorted(plan_mix.values(), key=lambda x: -x["amount"])],
        "provider_split": {k: _dec(v) for k, v in provider_split.items()},
        "empty": len(payments) == 0 and len(refunds) == 0,
        "note": "Captured payments only. Simulated and offline payments are separated so they are never mistaken for gateway revenue.",
    }


def members_analytics(db: Session, start: date, end: date) -> dict[str, Any]:
    today = ist_today()
    s_utc, e_utc = range_utc(start, end)
    joins = list(
        db.scalars(select(User).where(User.role == "MEMBER", User.created_at >= s_utc, User.created_at < e_utc, User.status != "ANONYMIZED")).all()
    )
    by_day: dict[str, int] = {}
    for u in joins:
        day = to_ist(u.created_at).date().isoformat()
        by_day[day] = by_day.get(day, 0) + 1
    active_now = len(_active_member_ids(db, today))
    suspended_now = len(_suspended_member_ids(db, today))
    expired_events = int(
        db.scalar(
            select(func.count()).select_from(Membership).where(
                Membership.status == "EXPIRED", Membership.ends_on >= start, Membership.ends_on <= end
            )
        )
        or 0
    )
    renewals = int(
        db.scalar(
            select(func.count()).select_from(MembershipEvent).where(
                MembershipEvent.type == "RENEWED", MembershipEvent.created_at >= s_utc, MembershipEvent.created_at < e_utc
            )
        )
        or 0
    )
    total_members = int(db.scalar(select(func.count()).select_from(User).where(User.role == "MEMBER", User.status != "ANONYMIZED")) or 0)
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "total_members": total_members,
        "new_joins": len(joins),
        "renewals": renewals,
        "expired_in_range": expired_events,
        "active_now": active_now,
        "suspended_now": suspended_now,
        "by_join_day": [{"date": k, "joins": v} for k, v in sorted(by_day.items())],
        "empty": len(joins) == 0 and renewals == 0 and expired_events == 0,
    }


def merchandise_analytics(db: Session, start: date, end: date) -> dict[str, Any]:
    s_utc, e_utc = range_utc(start, end)
    orders = list(db.scalars(select(MerchOrder).where(MerchOrder.created_at >= s_utc, MerchOrder.created_at < e_utc)).all())
    by_status: dict[str, int] = {}
    order_ids = []
    for o in orders:
        by_status[o.status] = by_status.get(o.status, 0) + 1
        order_ids.append(o.id)
    units_by_size: dict[str, int] = {}
    if order_ids:
        items = db.execute(
            select(MerchOrderItem.size, func.sum(MerchOrderItem.quantity)).where(MerchOrderItem.order_id.in_(order_ids)).group_by(MerchOrderItem.size)
        ).all()
        units_by_size = {size: int(qty or 0) for size, qty in items}
    merch_payments = db.scalars(
        select(Payment).where(
            Payment.purpose == "MERCHANDISE",
            Payment.status.in_(("CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED")),
            Payment.captured_at >= s_utc,
            Payment.captured_at < e_utc,
        )
    ).all()
    revenue = sum((Decimal(p.amount) for p in merch_payments), Decimal("0"))
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "orders_total": len(orders),
        "by_status": by_status,
        "units_by_size": units_by_size,
        "units_total": sum(units_by_size.values()),
        "recorded_revenue_inr": _dec(revenue),
        "empty": len(orders) == 0,
    }


def analytics_overview(db: Session, start: date, end: date, mode: str = "30d") -> dict[str, Any]:
    att = attendance_analytics(db, start, end)
    rev = revenue_analytics(db, start, end)
    mem = members_analytics(db, start, end)
    rep = report_service.report_stats(db, start, end)
    merch = merchandise_analytics(db, start, end)
    return {
        "range": {"preset": mode, "from": start.isoformat(), "to": end.isoformat()},
        "attendance": att,
        "revenue": rev,
        "members": mem,
        "reports": rep,
        "merchandise": merch,
        "empty": att["empty"] and rev["empty"] and mem["empty"] and rep["empty"] and merch["empty"],
    }
