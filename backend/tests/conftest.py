"""Pytest fixtures: real PostgreSQL (`royal_gym_test`) + Redis DB 1, cleaned per test.

The environment is fully configured *before* the API package is imported so the
cached Settings point at the test database, Redis DB 1 and a temporary local
storage directory. Provider credentials are blanked so live SMS/payments/push
can never be reached from tests.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_STORAGE_DIR = tempfile.mkdtemp(prefix="royal-gym-test-storage-")

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://royal:royal@localhost:5433/royal_gym_test",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/1")

os.environ["APP_ENV"] = "test"
os.environ["TEST_DATABASE_URL"] = TEST_DB_URL
os.environ["INLINE_OUTBOX"] = "1"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "true"
os.environ["REDIS_URL"] = TEST_REDIS_URL
os.environ["LOCAL_STORAGE_DIR"] = _STORAGE_DIR
os.environ["APP_BASE_URL"] = "http://localhost:8000"
os.environ["MEMBER_APP_URL"] = "http://localhost:3000"
os.environ["OWNER_APP_URL"] = "http://localhost:3001"
os.environ["BOOTSTRAP_OWNER_EMAIL"] = "owner@royalgym.local"
os.environ["BOOTSTRAP_OWNER_PASSWORD"] = "RoyalGym@2026"
os.environ["SMS_PROVIDER"] = "dev"
os.environ["DEV_OTP_IN_LOGS"] = "false"
os.environ["COOKIE_SECURE"] = "false"
os.environ["COOKIE_DOMAIN"] = ""
os.environ["TRUSTED_PROXY_COUNT"] = "1"
# Valid, deterministic test-only Fernet keys (never used outside tests). Overrides any local .env values.
os.environ["DEVICE_TOKEN_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(hashlib.sha256(b"royal-gym-test-device-key").digest()).decode()
os.environ["OWNER_TOTP_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(hashlib.sha256(b"royal-gym-test-totp-key").digest()).decode()
for _key in (
    "MSG91_AUTH_KEY",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_VERIFY_SERVICE_SID",
    "RAZORPAY_KEY_ID",
    "RAZORPAY_KEY_SECRET",
    "RAZORPAY_WEBHOOK_SECRET",
    "STORAGE_ENDPOINT",
    "STORAGE_ACCESS_KEY",
    "STORAGE_SECRET_KEY",
    "FCM_PROJECT_ID",
    "FCM_SERVICE_ACCOUNT_FILE",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_EMERGENCY_TEMPLATE_NAME",
):
    os.environ[_key] = ""

import redis  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app import ratelimit  # noqa: E402
from app.config import get_settings, reset_settings_cache  # noqa: E402
from app.db import get_engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from rg_db.models import Base  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

REFERENCE_TABLES = ("plans", "exercises", "system_settings")
ALL_TABLES = list(Base.metadata.sorted_tables)
OTHER_TABLES = [t for t in ALL_TABLES if t.name not in REFERENCE_TABLES]


def _redis_client() -> redis.Redis:
    return redis.Redis.from_url(TEST_REDIS_URL, socket_connect_timeout=2, socket_timeout=2, protocol=2)


def _run_migrations() -> None:
    # Build an Alembic config without an ini file so env.py skips logging.fileConfig
    # (which would otherwise disable loggers created before the migration ran).
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "packages" / "database" / "migrations"))
    # Rebuild from base so the seeded reference rows are canonical even if a
    # previous test process mutated them (e.g. plan price change tests). Truncate
    # first so FK-referencing rows cannot block the downgrade's DELETE statements.
    from rg_db.db import make_engine
    from sqlalchemy import inspect

    temp_engine = make_engine(get_settings().database())
    try:
        with temp_engine.begin() as conn:
            tables = [t for t in inspect(conn).get_table_names() if t != "alembic_version"]
            if tables:
                quoted = ", ".join(f'"{t}"' for t in tables)
                conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    finally:
        temp_engine.dispose()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def _snapshot_reference() -> dict[str, tuple[object, list[dict]]]:
    snap: dict[str, tuple[object, list[dict]]] = {}
    with get_engine().connect() as conn:
        for name in REFERENCE_TABLES:
            table = Base.metadata.tables[name]
            rows = [dict(r._mapping) for r in conn.execute(select(table)).all()]
            snap[name] = (table, rows)
    return snap


@pytest.fixture(scope="session")
def settings(_database) -> object:
    """Cached Settings pointing at the test environment."""
    return get_settings()


@pytest.fixture(scope="session")
def _database():
    ratelimit.reset_redis_cache()
    reset_settings_cache()
    settings = get_settings()
    assert settings.is_test, "Tests must run with APP_ENV=test"
    assert "royal_gym_test" in settings.database(), f"Refusing to run tests against {settings.database()}"
    _run_migrations()
    init_db(settings.database())
    ratelimit.reset_redis_cache()
    snapshot = _snapshot_reference()
    yield snapshot
    with contextlib.suppress(Exception):
        get_engine().dispose()


@pytest.fixture(autouse=True)
def _clean_state(_database):
    engine = get_engine()
    names = ", ".join(f'"{t.name}"' for t in ALL_TABLES)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))
        for table, rows in _database.values():
            if rows:
                conn.execute(table.insert(), rows)
    shutil.rmtree(_STORAGE_DIR, ignore_errors=True)
    os.makedirs(_STORAGE_DIR, exist_ok=True)
    _redis_client().flushdb()
    yield


@pytest.fixture(autouse=True)
def fixed_otp(monkeypatch):
    from app.routers import auth as auth_router

    monkeypatch.setattr(auth_router, "new_otp_code", lambda: "135790")
    return "135790"


@pytest.fixture()
def db():
    from app.db import get_session_factory

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client():
    c = TestClient(app, base_url="http://localhost")
    try:
        yield c
    finally:
        c.close()


@pytest.fixture()
def client_factory():
    def _make() -> TestClient:
        return TestClient(app, base_url="http://localhost")

    return _make
