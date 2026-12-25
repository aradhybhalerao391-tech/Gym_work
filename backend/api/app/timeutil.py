"""UTC storage + Asia/Kolkata business date helpers."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC = UTC


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_ist(value: datetime) -> datetime:
    return ensure_utc(value).astimezone(IST)


def ist_today(now: datetime | None = None) -> date:
    return to_ist(now or utcnow()).date()


def ist_date(value: datetime) -> date:
    return to_ist(value).date()


def ist_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """UTC instants for [00:00 IST of day, 00:00 IST of next day)."""
    start = datetime.combine(day, time.min, tzinfo=IST).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=IST).astimezone(UTC)
    return start, end


def ist_iso(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return to_ist(value).isoformat()
    return value.isoformat()


def format_ist(value: datetime | None, fmt: str = "%d %b %Y, %I:%M %p IST") -> str | None:
    if value is None:
        return None
    return to_ist(value).strftime(fmt)


def add_days(day: date, days: int) -> date:
    return day + timedelta(days=days)


def membership_end(start: date, duration_days: int) -> date:
    """Inclusive end date for a plan of N days starting on `start`."""
    if duration_days <= 0:
        raise ValueError("duration_days must be positive")
    return start + timedelta(days=duration_days - 1)
