import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get_settings
from app.db.session import SessionLocal
from app.ingest.pipeline import run_ingest

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _scheduled_ingest() -> None:
    db = SessionLocal()
    try:
        run_ingest(db, trigger="scheduler")
    except Exception:
        logger.exception("Scheduled ingest failed")
    finally:
        db.close()


def start_scheduler() -> None:
    settings = get_settings()
    if not settings.scheduler_enabled:
        return
    if scheduler.running:
        return
    scheduler.add_job(_scheduled_ingest, "cron", hour=settings.scheduler_hour, id="daily_ingest", replace_existing=True)
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
