from datetime import datetime, timezone

from app.db.models import Job

ACTIVE = "active"
SUSPECTED = "suspected_closed"
CLOSED = "closed"
UNKNOWN = "unknown"
OUT_OF_SCOPE = "out_of_scope"
LISTABLE_STATUSES = {ACTIVE, SUSPECTED, "open"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def mark_seen(job: Job) -> None:
    now = utcnow()
    if job.first_seen_at is None:
        job.first_seen_at = now
    job.last_seen_at = now
    job.last_checked_at = now
    job.consecutive_misses = 0
    job.miss_count = 0
    job.status = ACTIVE
    job.closed_at = None


def mark_checked(job: Job) -> None:
    job.last_checked_at = utcnow()


def mark_closed(job: Job, reason: str) -> None:
    job.status = CLOSED
    job.closed_at = utcnow()
    job.last_checked_at = job.closed_at
    job.labels = {**(job.labels or {}), "close_reason": reason}


def mark_out_of_scope(job: Job, reason: str) -> None:
    job.status = OUT_OF_SCOPE
    job.last_checked_at = utcnow()
    job.labels = {**(job.labels or {}), "scope_reason": reason, "hidden": True}


def apply_out_of_scope(jobs: list[Job], published_ids: set[str], target_ids: set[str]) -> None:
    for job in jobs:
        if job.status == CLOSED:
            continue
        if job.external_id in published_ids and job.external_id not in target_ids:
            mark_out_of_scope(job, "not_in_target_filter")


def apply_complete_crawl_misses(jobs: list[Job], seen_ids: set[str]) -> None:
    for job in jobs:
        if job.external_id in seen_ids or job.status in {CLOSED, OUT_OF_SCOPE}:
            continue
        job.consecutive_misses = (job.consecutive_misses or 0) + 1
        job.miss_count = job.consecutive_misses
        job.last_checked_at = utcnow()
        if job.consecutive_misses >= 2:
            mark_closed(job, "two_complete_misses")
        else:
            job.status = SUSPECTED
