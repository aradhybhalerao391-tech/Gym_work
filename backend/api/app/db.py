"""Database engine/session wiring for the API."""

from __future__ import annotations

from collections.abc import Iterator

from rg_db.db import make_engine, make_session_factory
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def init_db(url: str | None = None) -> sessionmaker[Session]:
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    settings = get_settings()
    _engine = make_engine(
        url or settings.database(),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        pool_recycle=settings.db_pool_recycle_seconds,
        statement_timeout_ms=settings.db_statement_timeout_ms,
    )
    _session_factory = make_session_factory(_engine)
    return _session_factory


def get_engine() -> Engine:
    if _engine is None:
        init_db()
    assert _engine is not None
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        init_db()
    assert _session_factory is not None
    return _session_factory


def get_db() -> Iterator[Session]:
    """Request-scoped session. Commits on success, rolls back on exception."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
