"""Standalone background worker entrypoint for ROYAL GYM.

Runs the transactional outbox dispatcher and periodic maintenance tasks outside
the API web process when deployed with dedicated worker processes.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT / "backend" / "api", ROOT / "packages" / "database", ROOT / "backend" / "ml"):
    s = str(extra)
    if s not in sys.path:
        sys.path.insert(0, s)

from app import jobs  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_session_factory, init_db  # noqa: E402
from app.observability import configure_logging  # noqa: E402
from app.scheduler import MAINTENANCE_INTERVAL_SECONDS, OUTBOX_INTERVAL_SECONDS  # noqa: E402

log = logging.getLogger("royal_gym.worker")


def run_once(*, run_maintenance: bool = True) -> dict[str, object]:
    """Run one outbox dispatch pass and optional maintenance cycle."""
    session = get_session_factory()()
    result: dict[str, object] = {}
    try:
        result["outbox_processed"] = jobs.dispatch_outbox(session)
        session.commit()
        if run_maintenance:
            result["maintenance"] = jobs.run_maintenance(session)
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return result


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.log_json or settings.is_production)
    settings.check_production_safety()
    init_db(settings.database())
    running = True

    def _stop(_signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    last_maintenance = time.monotonic() - MAINTENANCE_INTERVAL_SECONDS
    log.info("Worker started (env=%s)", settings.app_env)
    while running:
        due_maintenance = (time.monotonic() - last_maintenance) >= MAINTENANCE_INTERVAL_SECONDS
        if due_maintenance:
            last_maintenance = time.monotonic()
        try:
            out = run_once(run_maintenance=due_maintenance)
            if due_maintenance:
                log.info("Worker maintenance complete: %s", out)
        except Exception as exc:
            log.warning("Worker iteration failed: %s", exc)
        time.sleep(OUTBOX_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
