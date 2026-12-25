"""Engine/session factory helpers (synchronous SQLAlchemy 2 with psycopg 3)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DEV_URL = "postgresql+psycopg://royal:royal@localhost:5433/royal_gym"
DEFAULT_TEST_URL = "postgresql+psycopg://royal:royal@localhost:5433/royal_gym_test"


def normalize_db_url(url: str) -> str:
    """Accept asyncpg/psycopg URLs and return a sync psycopg3 URL."""
    if url.startswith("postgresql+asyncpg://"):
        url = url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def get_database_url(env: str | None = None) -> str:
    env = env or os.environ.get("APP_ENV", "development")
    if env == "test":
        return normalize_db_url(os.environ.get("TEST_DATABASE_URL") or DEFAULT_TEST_URL)
    return normalize_db_url(os.environ.get("DATABASE_URL") or DEFAULT_DEV_URL)


def make_engine(
    url: str | None = None,
    *,
    echo: bool = False,
    pool_size: int = 10,
    max_overflow: int = 10,
    pool_timeout: int = 10,
    pool_recycle: int = 1800,
    statement_timeout_ms: int = 15000,
) -> Engine:
    normalized = normalize_db_url(url or get_database_url())
    connect_args: dict[str, object] = {}
    if normalized.startswith("postgresql+psycopg://"):
        connect_args["connect_timeout"] = 5
        if statement_timeout_ms and statement_timeout_ms > 0:
            connect_args["options"] = f"-c statement_timeout={int(statement_timeout_ms)}"
    return create_engine(
        normalized,
        echo=echo,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        connect_args=connect_args,
        future=True,
    )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
