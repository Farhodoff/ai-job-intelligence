from sqlalchemy.orm import Session

from app.db.models import Job, JobFact
from app.extract.llm import extract_with_llm, merge_llm_facts
from app.extract.rules import Extraction
from app.ingest import japan_dev, tokyo_dev


def parse_source_job(source_slug: str, html: str, url: str) -> Extraction | None:
    if source_slug == japan_dev.SOURCE_SLUG:
        return japan_dev.parse_job(html, url)
    if source_slug == tokyo_dev.SOURCE_SLUG:
        return tokyo_dev.parse_job(html, url)
    return None


def extract_job(db: Session, job: Job, html: str, source_slug: str) -> Extraction | None:
    extraction = parse_source_job(source_slug, html, job.url)
    if extraction is None:
        return None
    llm_facts = extract_with_llm(extraction.description_text or job.description_text, job.url)
    merge_llm_facts(extraction, llm_facts, extraction.description_text or "")
    apply_extraction(db, job, extraction)
    return extraction


def apply_extraction(db: Session, job: Job, extraction: Extraction) -> None:
    job.title = extraction.title
    job.company = extraction.company
    job.location = extraction.location
    job.salary_min = extraction.salary_min
    job.salary_max = extraction.salary_max
    job.salary_currency = extraction.salary_currency
    job.remote_level = extraction.remote_level
    job.overseas_ok = extraction.overseas_ok
    job.overseas_conflict = extraction.overseas_conflict
    job.japanese_level = extraction.japanese_level
    job.graduate_year = extraction.graduate_year
    job.is_new_grad = extraction.is_new_grad
    job.stack = extraction.stack
    job.description_text = extraction.description_text
    job.labels = extraction.labels
    db.query(JobFact).filter(JobFact.job_id == job.id).delete()
    for fact in extraction.facts:
        db.add(
            JobFact(
                job_id=job.id,
                field=fact.field,
                value=fact.value,
                confidence=fact.confidence,
                quote=fact.quote,
                source_url=job.url,
            )
        )
