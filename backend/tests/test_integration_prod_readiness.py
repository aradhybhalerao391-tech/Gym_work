"""Integration tests for N+1 fix, SQLi safety, Redis caching, ops metrics RBAC, and cookies."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from app import cache
from app.config import Settings
from app.deps import clear_session_cookies, client_ip
from app.services import owner_ops
from app.timeutil import ist_today
from fastapi import Response
from helpers import make_owner, member_login, mget, oget, opost, owner_login
from rg_db.models import MemberProfile, Membership, Plan, User
from sqlalchemy import event, select

pytestmark = pytest.mark.integration


def test_list_members_avoids_n_plus_one_queries(db) -> None:
    plan = db.scalar(select(Plan).where(Plan.code == "MONTHLY"))
    today = ist_today()
    for i in range(15):
        u = User(role="MEMBER", status="ACTIVE", full_name=f"Member {i:02d}", phone=f"+91970000{i:04d}", username=f"member{i:02d}")
        db.add(u)
        db.flush()
        db.add(MemberProfile(user_id=u.id, email=f"member{i:02d}@example.com"))
        db.add(
            Membership(
                member_user_id=u.id,
                plan_id=plan.id,
                plan_code=plan.code,
                plan_name=plan.name,
                price=plan.price,
                duration_days=plan.duration_days,
                starts_on=today,
                ends_on=today + timedelta(days=29),
                status="ACTIVE",
                source="MANUAL",
            )
        )
    db.commit()

    count = 0

    def _count_queries(_conn, _cursor, _statement, _parameters, _context, _executemany):
        nonlocal count
        count += 1

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", _count_queries)
    try:
        res = owner_ops.list_members(db, limit=25, offset=0)
    finally:
        event.remove(engine, "before_cursor_execute", _count_queries)

    assert res["total"] >= 15
    assert len(res["data"]) >= 15
    # Before fix this executed ~3N+1 (>45) queries; now it is constant (COUNT + page + batch memberships = 3).
    assert count <= 4, f"Expected <=4 SQL queries for list_members, got {count}"


def test_sqli_payloads_are_safely_parameterized(client, db) -> None:
    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    payloads = [
        "' OR '1'='1",
        "'; DROP TABLE users; --",
        "%'; UNION SELECT password_hash FROM users --",
    ]
    for p in payloads:
        r_mem = oget(client, "/api/v1/owner/members", params={"query": p})
        assert r_mem.status_code == 200
        assert r_mem.json()["total"] == 0

        r_pay = oget(client, "/api/v1/owner/payments", params={"query": p})
        assert r_pay.status_code == 200
        assert r_pay.json()["total"] == 0


def test_public_plans_cache_and_invalidation(client, db) -> None:
    cache.invalidate_plans()
    r1 = client.get("/api/v1/public/plans")
    assert r1.status_code == 200
    initial_count = len(r1.json())

    # Second read hits cache
    assert isinstance(cache.cache_get(cache.KEY_PUBLIC_PLANS), list)

    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    created = opost(
        client,
        "/api/v1/owner/plans",
        json={"code": "CACHE_TEST_PLAN", "name": "Cache Test", "price_inr": 999, "duration_days": 30, "active": True},
        headers={"Idempotency-Key": "cache-test-plan-1"},
    )
    assert created.status_code == 201, created.text
    # Cache should be invalidated by plan creation.
    assert cache.cache_get(cache.KEY_PUBLIC_PLANS) is None

    r2 = client.get("/api/v1/public/plans")
    assert r2.status_code == 200
    assert len(r2.json()) == initial_count + 1


def test_ops_metrics_requires_owner_rbac(client, db) -> None:
    # Unauthenticated
    assert client.get("/api/v1/owner/ops/metrics").status_code == 401

    # Member forbidden
    member_login(client, "9666600001", "Metrics Member")
    assert mget(client, "/api/v1/owner/ops/metrics").status_code == 403

    # Owner allowed
    owner, secret = make_owner(db)
    owner_login(client, owner, secret)
    resp = oget(client, "/api/v1/owner/ops/metrics")
    assert resp.status_code == 200
    body = resp.json()
    assert "api" in body and "overall" in body["api"] and "p95_ms" in body["api"]["overall"]
    assert body["dependencies"]["database"]["ok"] is True
    assert body["dependencies"]["redis"]["ok"] is True
    assert "outbox" in body and "circuit_breakers" in body


def test_clear_session_cookies_includes_domain() -> None:
    resp = Response()
    settings = Settings(cookie_secure=True, cookie_domain=".royalgym.example")
    clear_session_cookies(resp, "OWNER", settings)
    set_cookies = [v.decode("latin-1") for k, v in resp.raw_headers if k.lower() == b"set-cookie"]
    assert any("rg_owner_session=" in c and "Domain=.royalgym.example" in c and "Secure" in c for c in set_cookies)
    assert any("rg_owner_csrf=" in c and "Domain=.royalgym.example" in c for c in set_cookies)


def test_client_ip_respects_trusted_proxy_count(monkeypatch) -> None:
    req = MagicMock()
    req.headers = {"x-forwarded-for": "203.0.113.10, 10.0.0.1"}
    req.client.host = "127.0.0.1"

    monkeypatch.setattr("app.deps.get_settings", lambda: Settings(trusted_proxy_count=0))
    assert client_ip(req) == "127.0.0.1"

    monkeypatch.setattr("app.deps.get_settings", lambda: Settings(trusted_proxy_count=1))
    assert client_ip(req) == "10.0.0.1"

    monkeypatch.setattr("app.deps.get_settings", lambda: Settings(trusted_proxy_count=2))
    assert client_ip(req) == "203.0.113.10"
