import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get_settings
from app.db.session import SessionLocal
from app.ingest.queue import enqueue_run
from app.observability import log_event

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _scheduled_ingest() -> None:
    db = SessionLocal()
    try:
        enqueue_run(db, trigger="scheduler")
        log_event("scheduler_enqueued", trigger="scheduler")
    except Exception:
        logger.exception("Scheduled enqueue failed")
    finally:
        db.close()


def start_scheduler() -> None:
    settings = get_settings()
    if not settings.scheduler_enabled:
        return
    if scheduler.running:
        return
    scheduler.add_job(
        _scheduled_ingest,
        "interval",
        minutes=settings.scheduler_interval_minutes,
        id="hourly_ingest",
        replace_existing=True,
    )
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    import time
    start_scheduler()
    try:
        while True:
            time.sleep(60)
    finally:
        stop_scheduler()
