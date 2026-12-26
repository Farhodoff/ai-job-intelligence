from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Notification, NotificationOutbox
from app.ingest.queue import utcnow
from app.observability import log_event

FUTURE_PROVIDER_NOTE = (
    "A future opt-in provider (email or Telegram) would consume pending outbox rows "
    "with channel set to that provider, using the same idempotency_key. No external "
    "delivery is implemented."
)


def enqueue_outbox(db: Session, notification: Notification, *, idempotency_key: str, payload: dict) -> NotificationOutbox | None:
    key = idempotency_key[:255]
    existing = db.query(NotificationOutbox).filter(NotificationOutbox.idempotency_key == key).one_or_none()
    if existing:
        return existing
    row = NotificationOutbox(
        notification_id=notification.id,
        idempotency_key=key,
        channel="local",
        status="pending",
        attempts=0,
        next_retry_at=utcnow(),
        payload=payload,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.flush()
        return db.query(NotificationOutbox).filter(NotificationOutbox.idempotency_key == key).one_or_none()
    return row


def process_outbox(db: Session, *, fail: bool = False) -> int:
    settings = get_settings()
    now = utcnow()
    rows = (
        db.query(NotificationOutbox)
        .filter(
            NotificationOutbox.status == "pending",
            NotificationOutbox.next_retry_at <= now,
        )
        .order_by(NotificationOutbox.id.asc())
        .limit(100)
        .all()
    )
    sent = 0
    for row in rows:
        row.attempts += 1
        if fail:
            row.last_error = "forced_failure"
            if row.attempts >= settings.outbox_max_attempts:
                row.status = "failed"
            else:
                row.next_retry_at = now + timedelta(minutes=2 * row.attempts)
            continue
        try:
            _local_sink(row)
            row.status = "sent"
            row.sent_at = now
            row.last_error = None
            sent += 1
        except Exception as exc:  # pragma: no cover - local sink is deterministic
            row.last_error = type(exc).__name__
            if row.attempts >= settings.outbox_max_attempts:
                row.status = "failed"
            else:
                row.next_retry_at = now + timedelta(minutes=2 * row.attempts)
    db.commit()
    if sent:
        log_event("outbox_processed", sent=sent)
    return sent


def _local_sink(row: NotificationOutbox) -> None:
    payload = dict(row.payload or {})
    payload["delivered_via"] = "local"
    payload["provider_note"] = FUTURE_PROVIDER_NOTE
    row.payload = payload
