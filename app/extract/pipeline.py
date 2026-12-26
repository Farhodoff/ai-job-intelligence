from sqlalchemy.orm import Session

from app.db.models import Job, JobFact
from app.extract.engine import extract_from_html
from app.extract.llm import extract_with_llm, merge_llm_facts
from app.extract.rules import Extraction


def parse_source_job(source_slug: str, html: str, url: str) -> Extraction | None:
    return extract_from_html(html, url, source_slug)


def extract_job(db: Session, job: Job, html: str, source_slug: str) -> Extraction | None:
    extraction = parse_source_job(source_slug, html, job.url)
    if extraction is None:
        return None
    llm_facts, usage = extract_with_llm(extraction.description_text or job.description_text, job.url)
    merge_llm_facts(extraction, llm_facts, extraction.description_text or "")
    if usage:
        extraction.labels["llm_usage"] = usage
    apply_extraction(db, job, extraction)
    return extraction


def apply_extraction(db: Session, job: Job, extraction: Extraction) -> None:
    job.title = extraction.title
    job.company = extraction.company
    job.location = extraction.location
    job.salary_min = extraction.salary_min
    job.salary_max = extraction.salary_max
    job.salary_currency = extraction.salary_currency
    job.salary_period = extraction.salary_period
    job.salary_compensation = extraction.salary_compensation
    job.salary_bonus = extraction.salary_bonus
    job.salary_raw = extraction.salary_raw
    job.remote_level = extraction.remote_level
    job.work_mode = extraction.work_mode
    job.work_location = extraction.work_location
    job.overseas_ok = extraction.overseas_ok
    job.overseas_conflict = extraction.overseas_conflict
    job.overseas_application = extraction.overseas_application
    job.overseas_employment = extraction.overseas_employment
    job.uzbekistan_eligibility = extraction.uzbekistan_eligibility
    job.relocation = extraction.relocation
    job.visa_coe_support = extraction.visa_coe_support
    job.payment_contract_eligibility = extraction.payment_contract_eligibility
    job.japanese_level = extraction.japanese_level
    job.jlpt_level = extraction.jlpt_level
    job.english_requirement = extraction.english_requirement
    job.graduate_year = extraction.graduate_year
    job.graduation_cohort = extraction.graduation_cohort
    job.is_new_grad = extraction.is_new_grad
    job.experience_min_years = extraction.experience_min_years
    job.seniority = extraction.seniority
    job.experience_kind = extraction.experience_kind
    job.employment_type = extraction.employment_type
    job.working_hours = extraction.working_hours
    job.start_date = extraction.start_date
    job.deadline = extraction.deadline
    job.deadline_status = extraction.deadline_status
    job.stack = extraction.stack
    job.description_text = extraction.description_text
    claims = _unique_claims(extraction.facts)
    job.labels = {
        **(job.labels or {}),
        **(extraction.labels or {}),
        "claims": claims,
        "attendance": extraction.attendance or (extraction.labels or {}).get("attendance") or extraction.work_mode,
    }
    db.query(JobFact).filter(JobFact.job_id == job.id, JobFact.is_current.is_(True)).update(
        {"is_current": False},
        synchronize_session=False,
    )
    for fact in extraction.facts:
        db.add(
            JobFact(
                job_id=job.id,
                field=fact.field,
                value=fact.value,
                raw_value=fact.raw_value,
                confidence=fact.confidence,
                quote=fact.quote,
                json_path=fact.json_path,
                structured_value=fact.structured_value,
                extraction_method=fact.extraction_method,
                claim_kind=fact.claim_kind or "evidence",
                status=fact.status,
                observed_at=fact.observed_at,
                source_url=job.url,
                is_current=True,
            )
        )


def _unique_claims(facts) -> dict:
    grouped: dict[str, list] = {}
    for fact in facts:
        grouped.setdefault(fact.field, []).append(fact)
    claims: dict[str, dict] = {}
    for field_name, items in grouped.items():
        values = {item.value for item in items}
        claims[field_name] = {
            "value": next(iter(values)) if len(values) == 1 else "conflicting",
            "sources": [
                {
                    "value": item.value,
                    "method": item.extraction_method,
                    "quote": (item.quote or "")[:180],
                    "json_path": item.json_path,
                    "status": item.status,
                }
                for item in items
            ],
            "contradiction": len(values) > 1,
        }
    return claims
