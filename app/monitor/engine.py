import hashlib
from datetime import date

from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    IngestRun,
    Job,
    MatchSnapshot,
    Notification,
    NotificationOutbox,
    UserApplication,
    UserProfile,
)
from app.ingest.queue import utcnow
from app.match.eligibility import evaluate_eligibility
from app.match.profile import CandidateProfile
from app.monitor.outbox import enqueue_outbox, process_outbox
from app.observability import log_event

ALERTABLE = {"eligible", "confirmed_eligible"}


def fingerprint(job: Job, eligibility: str) -> str:
    raw = "|".join(
        [
            eligibility,
            str(job.salary_min),
            str(job.salary_max),
            str(job.deadline),
            str(job.work_mode),
            str(job.status),
            str(job.last_changed_at),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def evaluate_after_ingest(db: Session, run: IngestRun) -> dict:
    if run.status not in {"completed", "partial"}:
        return {"skipped": True, "reason": run.status}
    complete = _crawl_complete(run)
    profiles = db.query(UserProfile).filter(UserProfile.monitoring_enabled.is_(True)).all()
    jobs = (
        db.query(Job)
        .options(joinedload(Job.facts), joinedload(Job.source))
        .filter(Job.duplicate_of_id.is_(None))
        .all()
    )
    stats = {"profiles": 0, "events": 0, "baseline": 0}
    for profile in profiles:
        stats["profiles"] += 1
        created = _evaluate_profile(db, profile, jobs, run, complete)
        stats["events"] += created
        if not profile.baseline_ready:
            stats["baseline"] += 1
            profile.baseline_ready = True
        profile.last_evaluated_at = utcnow()
    db.commit()
    process_outbox(db)
    log_event("monitor_evaluated", run_id=run.id, **stats)
    return stats


def _crawl_complete(run: IngestRun) -> bool:
    if run.status != "completed":
        return False
    sources = (run.stats or {}).get("sources") or {}
    if not sources:
        return True
    return all((item or {}).get("complete") or (item or {}).get("result") == "completed" for item in sources.values())


def _evaluate_profile(
    db: Session,
    profile: UserProfile,
    jobs: list[Job],
    run: IngestRun,
    complete: bool,
) -> int:
    candidate = CandidateProfile.model_validate(profile.payload or {})
    existing = {
        row.job_id: row
        for row in db.query(MatchSnapshot).filter(MatchSnapshot.profile_id == profile.id).all()
    }
    saved_ids = {
        row.job_id
        for row in db.query(UserApplication)
        .filter(UserApplication.user_id == profile.user_id)
        .all()
    }
    first_run = not profile.baseline_ready
    created_events = 0
    for job in jobs:
        eligibility = evaluate_eligibility(job, candidate).status
        fp = fingerprint(job, eligibility)
        prev = existing.get(job.id)
        prev_copy = None
        if prev is not None:
            prev_copy = MatchSnapshot(
                user_id=prev.user_id,
                profile_id=prev.profile_id,
                job_id=prev.job_id,
                eligibility=prev.eligibility,
                salary_min=prev.salary_min,
                salary_max=prev.salary_max,
                deadline=prev.deadline,
                work_mode=prev.work_mode,
                job_status=prev.job_status,
                fingerprint=prev.fingerprint,
            )
        _upsert_snapshot(db, profile, job, eligibility, fp, prev)
        if first_run:
            continue
        events = _diff_events(profile, job, eligibility, prev_copy, saved_ids, complete)
        for event in events:
            if _emit(db, profile, job, run, event):
                created_events += 1
    if complete and not first_run:
        for job_id in saved_ids:
            job = next((item for item in jobs if item.id == job_id), None)
            if job is None or job.status != "closed":
                continue
            event = {
                "type": "saved_job_closed",
                "reason": "Saved vacancy closed after a complete crawl.",
                "eligibility": "incompatible",
            }
            if _emit(db, profile, job, run, event):
                created_events += 1
    return created_events


def _upsert_snapshot(
    db: Session,
    profile: UserProfile,
    job: Job,
    eligibility: str,
    fp: str,
    prev: MatchSnapshot | None,
) -> None:
    if prev is None:
        db.add(
            MatchSnapshot(
                user_id=profile.user_id,
                profile_id=profile.id,
                job_id=job.id,
                eligibility=eligibility,
                salary_min=job.salary_min,
                salary_max=job.salary_max,
                deadline=job.deadline,
                work_mode=job.work_mode,
                job_status=job.status,
                fingerprint=fp,
            )
        )
        return
    prev.eligibility = eligibility
    prev.salary_min = job.salary_min
    prev.salary_max = job.salary_max
    prev.deadline = job.deadline
    prev.work_mode = job.work_mode
    prev.job_status = job.status
    prev.fingerprint = fp


def _diff_events(
    profile: UserProfile,
    job: Job,
    eligibility: str,
    prev: MatchSnapshot | None,
    saved_ids: set[int],
    complete: bool,
) -> list[dict]:
    events: list[dict] = []
    if eligibility == "incompatible" and job.id not in saved_ids:
        return events
    if prev is None:
        if eligibility in ALERTABLE:
            events.append(
                {
                    "type": "new_eligible",
                    "reason": "Newly discovered eligible vacancy.",
                    "eligibility": eligibility,
                }
            )
        elif eligibility == "needs_verification" and profile.alert_needs_verification:
            events.append(
                {
                    "type": "new_needs_verification",
                    "reason": "Newly discovered vacancy still needs verification. This is not confirmed eligible.",
                    "eligibility": eligibility,
                    "uncertain": True,
                }
            )
        return events
    if prev.fingerprint == fingerprint(job, eligibility):
        return events
    if prev.eligibility != eligibility:
        if eligibility in ALERTABLE:
            events.append(
                {
                    "type": "became_eligible",
                    "reason": f"Eligibility changed from {prev.eligibility} to {eligibility}.",
                    "eligibility": eligibility,
                }
            )
        elif eligibility == "needs_verification" and profile.alert_needs_verification:
            events.append(
                {
                    "type": "became_needs_verification",
                    "reason": f"Eligibility changed from {prev.eligibility} to needs_verification. Uncertain.",
                    "eligibility": eligibility,
                    "uncertain": True,
                }
            )
    if eligibility in ALERTABLE or eligibility == "needs_verification" or job.id in saved_ids:
        changes = []
        if prev.salary_min != job.salary_min or prev.salary_max != job.salary_max:
            changes.append("salary")
        if prev.deadline != job.deadline:
            changes.append("deadline")
        if prev.work_mode != job.work_mode:
            changes.append("work_mode")
        if changes and (eligibility in ALERTABLE or job.id in saved_ids or profile.alert_needs_verification):
            if eligibility == "needs_verification" and not profile.alert_needs_verification and job.id not in saved_ids:
                pass
            else:
                events.append(
                    {
                        "type": "field_change",
                        "reason": "Changed: " + ", ".join(changes),
                        "eligibility": eligibility,
                        "uncertain": eligibility == "needs_verification",
                    }
                )
    if complete and job.id in saved_ids and job.status == "closed" and prev.job_status != "closed":
        events.append(
            {
                "type": "saved_job_closed",
                "reason": "Saved vacancy closed after a complete crawl.",
                "eligibility": "incompatible",
            }
        )
    return events


def _emit(db: Session, profile: UserProfile, job: Job, run: IngestRun, event: dict) -> bool:
    if event.get("eligibility") == "incompatible" and event["type"] != "saved_job_closed":
        return False
    version = fingerprint(job, event.get("eligibility") or "")
    key = f"{profile.user_id}:{profile.id}:{job.id}:{event['type']}:{version}"
    existing = db.query(NotificationOutbox).filter_by(idempotency_key=key[:255]).one_or_none()
    if existing:
        return False
    evidence = {
        "job_id": job.id,
        "url": job.url,
        "title": job.title,
        "company": job.company,
        "overseas_application": job.overseas_application,
        "overseas_employment": job.overseas_employment,
        "uzbekistan_eligibility": job.uzbekistan_eligibility,
        "payment_contract_eligibility": job.payment_contract_eligibility,
        "eligibility": event.get("eligibility"),
        "uncertain": bool(event.get("uncertain")),
        "note": "Overseas application is not Uzbekistan employment.",
    }
    notification = Notification(
        user_id=profile.user_id,
        profile_id=profile.id,
        job_id=job.id,
        event_type=event["type"],
        reason=event["reason"],
        evidence=evidence,
        ingest_run_id=run.id,
        job_version=version,
    )
    db.add(notification)
    db.flush()
    enqueue_outbox(
        db,
        notification,
        idempotency_key=key,
        payload={"event_type": event["type"], "job_id": job.id, "reason": event["reason"]},
    )
    return True


def _deadline(value: date | None) -> str:
    return value.isoformat() if value else ""
