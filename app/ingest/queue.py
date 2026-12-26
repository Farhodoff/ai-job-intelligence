from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import IngestRun, Source, SourceLease, WorkerHeartbeat
from app.observability import log_event

ACTIVE_RUN_STATES = {"queued", "running"}
TERMINAL_RUN_STATES = {"completed", "partial", "failed", "blocked"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enqueue_run(
    db: Session,
    trigger: str = "manual",
    source_slug: str | None = None,
    max_jobs: int | None = None,
) -> IngestRun:
    run = IngestRun(
        status="queued",
        trigger=trigger,
        source_slug=source_slug,
        max_jobs=max_jobs,
        stats={},
        queued_at=utcnow(),
        started_at=None,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    log_event("run_queued", run_id=run.id, source=source_slug or "*", trigger=trigger)
    return run


def recover_stale_runs(db: Session) -> int:
    now = utcnow()
    recovered = 0
    stale = (
        db.query(IngestRun)
        .filter(IngestRun.status == "running", IngestRun.lease_expires_at.is_not(None), IngestRun.lease_expires_at < now)
        .all()
    )
    for run in stale:
        run.status = "queued"
        run.lease_owner = None
        run.lease_expires_at = None
        run.error = "stale_lease_recovered"
        run.error_type = "crash_recovery"
        db.query(SourceLease).filter(SourceLease.run_id == run.id).delete()
        recovered += 1
        log_event("run_recovered", run_id=run.id, source=run.source_slug or "*", error_type="crash_recovery")
    if recovered:
        db.commit()
    expired_leases = db.query(SourceLease).filter(SourceLease.expires_at < now).all()
    for lease in expired_leases:
        db.delete(lease)
    if expired_leases:
        db.commit()
    return recovered


def claim_next_run(db: Session, worker_id: str) -> IngestRun | None:
    recover_stale_runs(db)
    now = utcnow()
    settings = get_settings()
    candidates = (
        db.query(IngestRun)
        .filter(IngestRun.status == "queued")
        .order_by(IngestRun.id.asc())
        .all()
    )
    for run in candidates:
        source_ids = _source_ids_for_run(db, run)
        if not source_ids:
            continue
        if _sources_busy(db, source_ids, now):
            continue
        run.status = "running"
        run.started_at = now
        run.attempt = (run.attempt or 0) + 1
        run.lease_owner = worker_id
        run.lease_expires_at = now + timedelta(seconds=settings.ingest_lease_seconds)
        run.heartbeat_at = now
        run.error = None
        for source_id in source_ids:
            db.merge(
                SourceLease(
                    source_id=source_id,
                    run_id=run.id,
                    owner=worker_id,
                    expires_at=run.lease_expires_at,
                )
            )
        db.commit()
        db.refresh(run)
        log_event("run_claimed", run_id=run.id, source=run.source_slug or "*", worker_id=worker_id)
        return run
    return None


def heartbeat(db: Session, worker_id: str, run: IngestRun | None = None, status: str = "idle") -> None:
    now = utcnow()
    settings = get_settings()
    row = db.get(WorkerHeartbeat, worker_id)
    if row is None:
        row = WorkerHeartbeat(worker_id=worker_id, last_seen_at=now, status=status)
        db.add(row)
    row.last_seen_at = now
    row.status = status
    row.last_run_id = run.id if run else row.last_run_id
    if run is not None:
        run.heartbeat_at = now
        run.lease_expires_at = now + timedelta(seconds=settings.ingest_lease_seconds)
        db.query(SourceLease).filter(SourceLease.run_id == run.id).update(
            {"expires_at": run.lease_expires_at},
            synchronize_session=False,
        )
    db.commit()


def release_run(db: Session, run: IngestRun) -> None:
    db.query(SourceLease).filter(SourceLease.run_id == run.id).delete()
    run.lease_owner = None
    run.lease_expires_at = None
    db.commit()


def _source_ids_for_run(db: Session, run: IngestRun) -> list[int]:
    query = db.query(Source)
    if run.source_slug:
        query = query.filter(Source.slug == run.source_slug)
    return [row.id for row in query.order_by(Source.id.asc()).all()]


def _sources_busy(db: Session, source_ids: list[int], now: datetime) -> bool:
    busy = (
        db.query(SourceLease)
        .filter(SourceLease.source_id.in_(source_ids), SourceLease.expires_at >= now)
        .first()
    )
    return busy is not None
