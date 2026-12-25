"""In-process background scheduler (single deployment process).

Runs the transactional outbox dispatcher and periodic maintenance jobs. Every
job is idempotent, so running the same functions from a CLI or a separate cron
is safe. Disabled automatically in tests (`APP_ENV=test`) or with
`SCHEDULER_ENABLED=false`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from . import jobs
from .config import get_settings
from .db import get_session_factory

log = logging.getLogger("royal_gym.scheduler")

OUTBOX_INTERVAL_SECONDS = 5.0
MAINTENANCE_INTERVAL_SECONDS = 60.0


def _run_once(*, run_maintenance: bool) -> dict[str, Any]:
    session = get_session_factory()()
    out: dict[str, Any] = {}
    try:
        out["outbox_processed"] = jobs.dispatch_outbox(session)
        session.commit()
        if run_maintenance:
            out["maintenance"] = jobs.run_maintenance(session)
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return out


def _tick(*, run_maintenance: bool) -> None:
    try:
        result = _run_once(run_maintenance=run_maintenance)
        if run_maintenance:
            log.info("Maintenance cycle: %s", result)
    except Exception as exc:  # pragma: no cover - logged, loop continues
        log.warning("Scheduler tick failed: %s", exc)


async def _loop(stop: asyncio.Event) -> None:
    last_maintenance = time.monotonic() - MAINTENANCE_INTERVAL_SECONDS + 2.0
    while not stop.is_set():
        run_maintenance = (time.monotonic() - last_maintenance) >= MAINTENANCE_INTERVAL_SECONDS
        if run_maintenance:
            last_maintenance = time.monotonic()
        try:
            await asyncio.to_thread(_tick, run_maintenance=run_maintenance)
        except Exception as exc:  # pragma: no cover
            log.warning("Scheduler iteration error: %s", exc)
        try:
            await asyncio.wait_for(stop.wait(), timeout=OUTBOX_INTERVAL_SECONDS)
        except TimeoutError:
            continue


def start_scheduler() -> tuple[asyncio.Task[None], asyncio.Event] | None:
    settings = get_settings()
    if settings.is_test or not settings.scheduler_enabled:
        return None
    stop = asyncio.Event()
    task = asyncio.create_task(_loop(stop), name="royal-gym-scheduler")
    return task, stop


async def stop_scheduler(handle: tuple[asyncio.Task[None], asyncio.Event] | None) -> None:
    if handle is None:
        return
    task, stop = handle
    stop.set()
    try:
        await asyncio.wait_for(task, timeout=10)
    except (TimeoutError, asyncio.CancelledError):
        task.cancel()
