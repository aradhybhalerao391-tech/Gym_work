"""Unit tests for UTC storage, Asia/Kolkata business dates, and inclusive memberships."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from app.errors import AppError
from app.serializers import s
from app.services.memberships import effective_status
from app.timeutil import IST, ist_date, ist_day_bounds_utc, ist_today, membership_end, to_ist
from rg_db.models import Membership


def test_ist_midnight_boundary() -> None:
    # 2026-12-21T18:29:59Z is 2026-12-21 23:59:59 IST
    before_midnight = datetime(2026, 12, 21, 18, 29, 59, tzinfo=UTC)
    assert ist_date(before_midnight) == date(2026, 12, 21)

    # 2026-12-21T18:30:00Z is 2026-12-22 00:00:00 IST
    at_midnight = datetime(2026, 12, 21, 18, 30, 0, tzinfo=UTC)
    assert ist_date(at_midnight) == date(2026, 12, 22)
    assert to_ist(at_midnight).tzinfo == IST


def test_ist_day_bounds_utc() -> None:
    start_utc, end_utc = ist_day_bounds_utc(date(2026, 12, 22))
    assert start_utc == datetime(2026, 12, 21, 18, 30, 0, tzinfo=UTC)
    assert end_utc == datetime(2026, 12, 22, 18, 30, 0, tzinfo=UTC)


def test_inclusive_membership_end_dates() -> None:
    # 30-day plan starting 1 Jan ends 30 Jan inclusive
    assert membership_end(date(2026, 1, 1), 30) == date(2026, 1, 30)
    # 90-day plan starting 1 Jan (non-leap 2026) ends 31 Mar
    assert membership_end(date(2026, 1, 1), 90) == date(2026, 3, 31)
    # Leap year 2024: 90-day plan starting 1 Jan ends 30 Mar
    assert membership_end(date(2024, 1, 1), 90) == date(2024, 3, 30)
    with pytest.raises(ValueError):
        membership_end(date(2026, 1, 1), 0)


def test_effective_membership_status_from_dates() -> None:
    m = Membership(
        plan_code="MONTHLY",
        plan_name="Monthly",
        price=Decimal("700.00"),
        duration_days=30,
        starts_on=date(2026, 1, 1),
        ends_on=date(2026, 1, 30),
        status="ACTIVE",
        source="ONLINE",
    )
    assert effective_status(m, date(2025, 12, 31)) == "SCHEDULED"
    assert effective_status(m, date(2026, 1, 1)) == "ACTIVE"
    assert effective_status(m, date(2026, 1, 30)) == "ACTIVE"
    # Even before the cron flips status, day after ends_on is effectively EXPIRED
    assert effective_status(m, date(2026, 1, 31)) == "EXPIRED"

    m.status = "SUSPENDED"
    assert effective_status(m, date(2026, 1, 15)) == "SUSPENDED"
    assert effective_status(m, date(2026, 1, 31)) == "EXPIRED"

    m.status = "CANCELLED"
    assert effective_status(m, date(2026, 1, 15)) == "CANCELLED"


def test_serializer_decimal_and_ist_today_and_error() -> None:
    assert s(Decimal("700")) == "700.00"
    assert s(Decimal("2000.5")) == "2000.50"
    assert s(datetime(2026, 12, 21, 18, 30, 0, tzinfo=UTC)) == "2026-12-21T18:30:00Z"
    assert ist_today(datetime(2026, 12, 21, 18, 30, 0, tzinfo=UTC)) == date(2026, 12, 22)
    err = AppError(409, "CONFLICT", "Already exists", {"id": "1"})
    assert err.status_code == 409 and err.code == "CONFLICT"
