from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session, joinedload

from app.api.schemas import (
    DemoItemOut,
    DemoOut,
    FactOut,
    HealthOut,
    IngestRunOut,
    JobDetailOut,
    JobListOut,
    JobOut,
    ManualImportIn,
    MatchItemOut,
    MatchOut,
    RequirementOut,
    SearchHitOut,
    SearchOut,
    SourceHealthOut,
    StatsOut,
)
from app.db.models import IngestRun, Job, JobFact, RawSnapshot, Source, WorkerHeartbeat
from app.db.session import get_db
from app.ingest.lifecycle import LISTABLE_STATUSES
from app.ingest.manual import import_records, parse_import_payload
from app.ingest.queue import enqueue_run
from app.match.profile import CandidateProfile
from app.match.service import match_jobs
from app.search.hybrid import search_jobs as hybrid_search
from app.security.auth import require_admin
from app.security.urls import public_http_url

router = APIRouter()


def job_to_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        source=job.source.slug,
        external_id=job.external_id,
        url=public_http_url(job.url),
        title=job.title,
        company=job.company,
        location=job.location,
        status=job.status,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_period=job.salary_period,
        salary_compensation=job.salary_compensation,
        salary_bonus=job.salary_bonus,
        salary_raw=job.salary_raw,
        remote_level=job.remote_level,
        work_mode=job.work_mode,
        work_location=job.work_location,
        overseas_ok=job.overseas_ok,
        overseas_conflict=job.overseas_conflict,
        overseas_application=job.overseas_application or "unknown",
        overseas_employment=job.overseas_employment or "unknown",
        uzbekistan_eligibility=job.uzbekistan_eligibility or "unknown",
        relocation=job.relocation or "unknown",
        visa_coe_support=job.visa_coe_support or "unknown",
        payment_contract_eligibility=job.payment_contract_eligibility or "unknown",
        japanese_level=job.japanese_level,
        jlpt_level=job.jlpt_level,
        english_requirement=job.english_requirement,
        graduate_year=job.graduate_year,
        graduation_cohort=job.graduation_cohort,
        is_new_grad=job.is_new_grad,
        experience_min_years=job.experience_min_years,
        seniority=job.seniority,
        experience_kind=job.experience_kind,
        employment_type=job.employment_type,
        working_hours=job.working_hours,
        start_date=job.start_date,
        deadline=job.deadline,
        deadline_status=job.deadline_status,
        stack=job.stack or [],
        duplicate_of_id=job.duplicate_of_id,
        first_seen_at=job.first_seen_at,
        last_seen_at=job.last_seen_at,
        last_changed_at=job.last_changed_at,
        last_checked_at=job.last_checked_at,
        closed_at=job.closed_at,
        ingest_kind=(job.labels or {}).get("ingest_kind"),
        live_crawl=(job.labels or {}).get("live_crawl"),
        live_verified=(job.labels or {}).get("live_verified"),
        verification_status=(job.labels or {}).get("verification_status"),
    )


def fact_to_out(fact) -> FactOut:
    payload = FactOut.model_validate(fact)
    return payload.model_copy(update={"source_url": public_http_url(payload.source_url)})


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    db.execute(text("SELECT 1"))
    worker = db.query(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc()).first()
    last_ok = (
        db.query(IngestRun)
        .filter(IngestRun.status.in_(["completed", "partial"]))
        .order_by(IngestRun.finished_at.desc())
        .first()
    )
    return HealthOut(
        status="ok",
        database="ok",
        worker_last_seen=worker.last_seen_at if worker else None,
        worker_status=worker.status if worker else None,
        last_successful_run_id=last_ok.id if last_ok else None,
        last_successful_run_at=last_ok.finished_at if last_ok else None,
    )


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


@router.post("/ingest/run", response_model=IngestRunOut, dependencies=[Depends(require_admin)])
def ingest_run(
    max_jobs: int | None = Query(default=None, ge=0),
    source: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> IngestRun:
    return enqueue_run(db, trigger="manual", source_slug=source, max_jobs=max_jobs)


@router.get("/ingest/runs", response_model=list[IngestRunOut])
def ingest_runs(db: Session = Depends(get_db)) -> list[IngestRun]:
    return db.query(IngestRun).order_by(IngestRun.id.desc()).limit(50).all()


@router.post("/ingest/manual", response_model=IngestRunOut, dependencies=[Depends(require_admin)])
def ingest_manual(body: ManualImportIn, db: Session = Depends(get_db)) -> IngestRun:
    records: list[dict] = []
    if body.jobs:
        records.extend(
            {
                "url": item.url,
                "title": item.title,
                "company": item.company,
                "text": item.text,
                "location": item.location,
                "format": "json",
            }
            for item in body.jobs
        )
    elif body.payload and body.format in {"csv", "json"}:
        records.extend(parse_import_payload(body.payload, body.format))
    elif body.url and body.text:
        records.append(
            {
                "url": body.url,
                "title": body.title,
                "company": body.company,
                "text": body.text,
                "location": body.location,
                "format": "text",
            }
        )
    else:
        raise HTTPException(status_code=400, detail="Provide vacancy URL and text, or CSV/JSON payload")
    return import_records(db, records)


@router.get("/jobs", response_model=JobListOut)
def list_jobs(
    source: str | None = None,
    stack: str | None = None,
    min_salary: int | None = None,
    japanese_level: str | None = None,
    remote: str | None = None,
    overseas_ok: str | None = None,
    graduate: bool | None = None,
    status: str | None = "active",
    include_duplicates: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> JobListOut:
    query = db.query(Job).options(joinedload(Job.source))
    if source:
        query = query.filter(Job.source.has(slug=source))
    if stack:
        query = query.filter(Job.stack.contains([stack]))
    if min_salary is not None:
        query = query.filter(
            or_(
                Job.salary_max >= min_salary,
                Job.salary_min >= min_salary,
            )
        )
    if japanese_level:
        query = query.filter(Job.japanese_level == japanese_level)
    if remote:
        query = query.filter(Job.remote_level == remote)
    if overseas_ok:
        query = query.filter(Job.overseas_ok == overseas_ok)
    if graduate is True:
        query = query.filter(or_(Job.is_new_grad.is_(True), Job.graduate_year.is_not(None)))
    if graduate is False:
        query = query.filter(Job.is_new_grad.is_(False), Job.graduate_year.is_(None))
    if status:
        if status in {"open", "active"}:
            query = query.filter(Job.status.in_(list(LISTABLE_STATUSES)))
        else:
            query = query.filter(Job.status == status)
    if not include_duplicates:
        query = query.filter(Job.duplicate_of_id.is_(None))
    total = query.count()
    items = query.order_by(Job.id.desc()).offset(offset).limit(limit).all()
    return JobListOut(total=total, items=[job_to_out(job) for job in items])


@router.get("/jobs/search", response_model=SearchOut)
def search_jobs(
    q: str = Query(min_length=1),
    mode: str = Query(default="hybrid"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    threshold: float | None = Query(default=None, ge=0, le=1),
    db: Session = Depends(get_db),
) -> SearchOut:
    result = hybrid_search(db, q, mode=mode, limit=limit, offset=offset, threshold=threshold)
    jobs = []
    if result.hits:
        found = (
            db.query(Job)
            .options(joinedload(Job.source))
            .filter(Job.id.in_([hit.job_id for hit in result.hits]))
            .all()
        )
        by_id = {job.id: job for job in found}
        jobs = [by_id[hit.job_id] for hit in result.hits if hit.job_id in by_id]
    items = [job_to_out(job) for job in jobs]
    hits = []
    jobs_by_id = {job.id: job for job in jobs}
    for hit in result.hits:
        job = jobs_by_id.get(hit.job_id)
        if job is None:
            continue
        hits.append(
            SearchHitOut(
                job=job_to_out(job),
                keyword_rank=hit.keyword_rank,
                semantic_rank=hit.semantic_rank,
                keyword_score=hit.keyword_score,
                semantic_score=hit.semantic_score,
                fused_score=hit.fused_score,
            )
        )
    return SearchOut(
        query=q,
        items=items,
        hits=hits,
        mode=result.mode,
        fallback=result.fallback,
        total=result.total,
        limit=limit,
        offset=offset,
    )


@router.get("/stats", response_model=StatsOut)
def inventory_stats(db: Session = Depends(get_db)) -> StatsOut:
    jobs_total = db.query(func.count(Job.id)).scalar() or 0
    unique_jobs = db.query(func.count(Job.id)).filter(Job.duplicate_of_id.is_(None)).scalar() or 0
    duplicate_jobs = jobs_total - unique_jobs
    closed_jobs = db.query(func.count(Job.id)).filter(Job.status == "closed").scalar() or 0
    out_of_scope_jobs = db.query(func.count(Job.id)).filter(Job.status == "out_of_scope").scalar() or 0
    listable_unique = (
        db.query(func.count(Job.id))
        .filter(Job.status.in_(list(LISTABLE_STATUSES)), Job.duplicate_of_id.is_(None))
        .scalar()
        or 0
    )
    last_ok = (
        db.query(IngestRun)
        .filter(IngestRun.status.in_(["completed", "partial"]))
        .order_by(IngestRun.finished_at.desc())
        .first()
    )
    sources = []
    for source in db.query(Source).order_by(Source.id.asc()).all():
        unique = (
            db.query(func.count(Job.id))
            .filter(Job.source_id == source.id, Job.duplicate_of_id.is_(None))
            .scalar()
            or 0
        )
        dups = (
            db.query(func.count(Job.id))
            .filter(Job.source_id == source.id, Job.duplicate_of_id.is_not(None))
            .scalar()
            or 0
        )
        run = (
            db.query(IngestRun)
            .filter(IngestRun.source_slug == source.slug)
            .order_by(IngestRun.id.desc())
            .first()
        )
        sources.append(
            SourceHealthOut(
                slug=source.slug,
                unique_jobs=unique,
                duplicate_jobs=dups,
                last_run_id=run.id if run else None,
                last_run_status=run.status if run else None,
                last_run_at=run.finished_at if run else None,
                last_error=run.error if run else None,
                live_crawl=None if run is None else bool((run.stats or {}).get("live_crawl", source.slug != "manual")),
            )
        )
    return StatsOut(
        raw_snapshots=db.query(func.count(RawSnapshot.id)).scalar() or 0,
        raw_facts=db.query(func.count(JobFact.id)).scalar() or 0,
        jobs_total=jobs_total,
        unique_jobs=unique_jobs,
        duplicate_jobs=duplicate_jobs,
        closed_jobs=closed_jobs,
        out_of_scope_jobs=out_of_scope_jobs,
        listable_unique_jobs=listable_unique,
        last_update=last_ok.finished_at if last_ok else None,
        sources=sources,
    )


@router.post("/match", response_model=MatchOut)
def match_profile(
    profile: CandidateProfile,
    q: str | None = Query(default=None),
    mode: str = Query(default="semantic"),
    limit: int = Query(default=5, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MatchOut:
    payload = match_jobs(
        db,
        profile,
        query=q,
        mode=mode,
        limit=limit,
        offset=offset,
        rejected_limit=200,
    )

    def _item(item: dict) -> MatchItemOut:
        return MatchItemOut(
            job=job_to_out(item["job"]),
            eligibility=item["eligibility"],
            score=item["score"],
            score_breakdown=item["score_breakdown"],
            requirements=[RequirementOut(**check) for check in item["requirements"]],
        )

    return MatchOut(
        total=payload["total"],
        rejected_total=payload.get("rejected_total", 0),
        eligible_total=payload.get("eligible_total", 0),
        needs_verification_total=payload.get("needs_verification_total", 0),
        incompatible_total=payload.get("incompatible_total", 0),
        limit=payload["limit"],
        offset=payload["offset"],
        items=[_item(item) for item in payload["items"]],
        rejected=[_item(item) for item in payload.get("rejected") or []],
    )


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
def get_job(job_id: int, db: Session = Depends(get_db)) -> JobDetailOut:
    job = (
        db.query(Job)
        .options(joinedload(Job.source), joinedload(Job.facts))
        .filter(Job.id == job_id)
        .one_or_none()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    base = job_to_out(job)
    return JobDetailOut(
        **base.model_dump(),
        description_text=job.description_text,
        labels=job.labels or {},
        facts=[
            fact_to_out(fact)
            for fact in sorted(
                job.facts,
                key=lambda item: (
                    0 if item.is_current else 1,
                    item.observed_at.isoformat() if item.observed_at else "",
                    item.id or 0,
                ),
            )
        ],
    )


@router.get("/demo/remote-vs-overseas", response_model=DemoOut)
def demo_remote_vs_overseas(db: Session = Depends(get_db)) -> DemoOut:
    jobs = (
        db.query(Job)
        .options(joinedload(Job.source), joinedload(Job.facts))
        .filter(Job.status.in_(list(LISTABLE_STATUSES)), Job.duplicate_of_id.is_(None))
        .filter(or_(Job.overseas_conflict.is_(True), Job.remote_level == "full"))
        .order_by(Job.overseas_conflict.desc(), Job.id.desc())
        .limit(50)
        .all()
    )
    items: list[DemoItemOut] = []
    for job in jobs:
        if job.overseas_conflict:
            reason = "Listing looks remote or open worldwide, but the posting requires Japan residence or blocks overseas work."
        elif job.remote_level == "full" and job.overseas_ok != "yes":
            reason = "Marked full remote, but overseas work is not clearly allowed."
        else:
            continue
        evidence = [
            fact_to_out(fact)
            for fact in job.facts
            if fact.field in {"overseas_ok", "overseas_conflict", "remote_level"}
        ]
        items.append(DemoItemOut(job=job_to_out(job), reason=reason, evidence=evidence))
    return DemoOut(items=items)
