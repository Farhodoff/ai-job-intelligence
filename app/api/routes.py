from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, text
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
    SearchOut,
)
from app.db.models import IngestRun, Job, JobEmbedding
from app.db.session import get_db
from app.ingest.pipeline import run_ingest
from app.search.embeddings import embed_text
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
        last_seen_at=job.last_seen_at,
        closed_at=job.closed_at,
    )


def fact_to_out(fact) -> FactOut:
    payload = FactOut.model_validate(fact)
    return payload.model_copy(update={"source_url": public_http_url(payload.source_url)})


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    db.execute(text("SELECT 1"))
    return HealthOut(status="ok", database="ok")


@router.post("/ingest/run", response_model=IngestRunOut, dependencies=[Depends(require_admin)])
def ingest_run(
    max_jobs: int | None = Query(default=None, ge=0),
    db: Session = Depends(get_db),
) -> IngestRun:
    return run_ingest(db, trigger="manual", max_jobs=max_jobs)


@router.get("/ingest/runs", response_model=list[IngestRunOut])
def ingest_runs(db: Session = Depends(get_db)) -> list[IngestRun]:
    return db.query(IngestRun).order_by(IngestRun.id.desc()).limit(50).all()


@router.get("/jobs", response_model=JobListOut)
def list_jobs(
    source: str | None = None,
    stack: str | None = None,
    min_salary: int | None = None,
    japanese_level: str | None = None,
    remote: str | None = None,
    overseas_ok: str | None = None,
    graduate: bool | None = None,
    status: str | None = "open",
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
        query = query.filter(Job.status == status)
    if not include_duplicates:
        query = query.filter(Job.duplicate_of_id.is_(None))
    total = query.count()
    items = query.order_by(Job.id.desc()).offset(offset).limit(limit).all()
    return JobListOut(total=total, items=[job_to_out(job) for job in items])


@router.get("/jobs/search", response_model=SearchOut)
def search_jobs(
    q: str = Query(min_length=1),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> SearchOut:
    vector = embed_text(q)
    jobs = (
        db.query(Job)
        .join(JobEmbedding)
        .options(joinedload(Job.source))
        .filter(Job.status == "open", Job.duplicate_of_id.is_(None))
        .order_by(JobEmbedding.embedding.cosine_distance(vector))
        .limit(limit)
        .all()
    )
    if not jobs:
        like = f"%{q}%"
        jobs = (
            db.query(Job)
            .options(joinedload(Job.source))
            .filter(
                Job.status == "open",
                or_(Job.title.ilike(like), Job.company.ilike(like), Job.description_text.ilike(like)),
            )
            .limit(limit)
            .all()
        )
    return SearchOut(query=q, items=[job_to_out(job) for job in jobs])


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
        facts=[fact_to_out(fact) for fact in job.facts],
    )


@router.get("/demo/remote-vs-overseas", response_model=DemoOut)
def demo_remote_vs_overseas(db: Session = Depends(get_db)) -> DemoOut:
    jobs = (
        db.query(Job)
        .options(joinedload(Job.source), joinedload(Job.facts))
        .filter(Job.status == "open", Job.duplicate_of_id.is_(None))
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
