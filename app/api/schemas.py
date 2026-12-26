from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.match.profile import CandidateProfile


class FactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    field: str
    value: str
    raw_value: str | None = None
    confidence: float
    quote: str
    json_path: str | None = None
    structured_value: str | None = None
    extraction_method: str | None = None
    claim_kind: str | None = None
    status: str | None = None
    observed_at: datetime | None = None
    source_url: str
    is_current: bool = True


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str
    url: str
    title: str
    company: str
    location: str | None
    status: str
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    salary_period: str | None = None
    salary_compensation: str | None = None
    salary_bonus: str | None = None
    salary_raw: str | None = None
    remote_level: str | None
    work_mode: str | None = None
    work_location: str | None = None
    overseas_ok: str
    overseas_conflict: bool
    overseas_application: str = "unknown"
    overseas_employment: str = "unknown"
    uzbekistan_eligibility: str = "unknown"
    relocation: str = "unknown"
    visa_coe_support: str = "unknown"
    payment_contract_eligibility: str = "unknown"
    japanese_level: str | None
    jlpt_level: str | None = None
    english_requirement: str | None = None
    graduate_year: str | None
    graduation_cohort: str | None = None
    is_new_grad: bool
    experience_min_years: float | None = None
    seniority: str | None = None
    experience_kind: str | None = None
    employment_type: str | None = None
    working_hours: str | None = None
    start_date: date | None = None
    deadline: date | None = None
    deadline_status: str | None = None
    stack: list[str]
    duplicate_of_id: int | None
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None
    last_changed_at: datetime | None = None
    last_checked_at: datetime | None = None
    closed_at: datetime | None
    ingest_kind: str | None = None
    live_crawl: bool | None = None
    live_verified: bool | None = None
    verification_status: str | None = None


class JobDetailOut(JobOut):
    description_text: str
    labels: dict
    facts: list[FactOut]


class JobListOut(BaseModel):
    total: int
    items: list[JobOut]


class ManualImportItem(BaseModel):
    url: str
    title: str = ""
    company: str = ""
    text: str = ""
    location: str | None = None


class ManualImportIn(BaseModel):
    url: str | None = None
    title: str = ""
    company: str = ""
    text: str = ""
    location: str | None = None
    format: str = "text"
    payload: str | None = None
    jobs: list[ManualImportItem] = Field(default_factory=list)


class IngestRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    status: str
    trigger: str
    source_slug: str | None = None
    stats: dict
    error: str | None
    error_type: str | None = None


class DemoItemOut(BaseModel):
    job: JobOut
    reason: str
    evidence: list[FactOut]


class DemoOut(BaseModel):
    title: str = "Full remote vs overseas work"
    explanation: str = (
        "Full remote or apply-from-abroad labels do not always mean the candidate can work from outside Japan."
    )
    items: list[DemoItemOut]


class HealthOut(BaseModel):
    status: str
    database: str
    worker_last_seen: datetime | None = None
    worker_status: str | None = None
    last_successful_run_id: int | None = None
    last_successful_run_at: datetime | None = None


class SearchHitOut(BaseModel):
    job: JobOut
    keyword_rank: int | None = None
    semantic_rank: int | None = None
    keyword_score: float | None = None
    semantic_score: float | None = None
    fused_score: float = 0.0


class SearchOut(BaseModel):
    query: str
    items: list[JobOut] = Field(default_factory=list)
    hits: list[SearchHitOut] = Field(default_factory=list)
    mode: str = "hybrid"
    fallback: str | None = None
    total: int = 0
    limit: int = 20
    offset: int = 0


class RequirementOut(BaseModel):
    name: str
    state: str
    job_value: str | None = None
    candidate_value: str | None = None
    reason: str
    evidence: list[dict] = Field(default_factory=list)


class MatchItemOut(BaseModel):
    job: JobOut
    eligibility: str
    score: float
    score_breakdown: dict
    requirements: list[RequirementOut]


class MatchOut(BaseModel):
    total: int
    rejected_total: int = 0
    eligible_total: int = 0
    needs_verification_total: int = 0
    incompatible_total: int = 0
    limit: int
    offset: int
    items: list[MatchItemOut]
    rejected: list[MatchItemOut] = Field(default_factory=list)
    score_disclaimer: str = "Moslik balli ishga olish ehtimoli emas."


class SourceHealthOut(BaseModel):
    slug: str
    unique_jobs: int
    duplicate_jobs: int
    last_run_id: int | None = None
    last_run_status: str | None = None
    last_run_at: datetime | None = None
    last_error: str | None = None
    live_crawl: bool | None = None


class StatsOut(BaseModel):
    raw_snapshots: int
    raw_facts: int
    jobs_total: int
    unique_jobs: int
    duplicate_jobs: int
    closed_jobs: int
    out_of_scope_jobs: int
    listable_unique_jobs: int
    last_update: datetime | None = None
    sources: list[SourceHealthOut] = Field(default_factory=list)


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    is_owner: bool


class ProfileStateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payload: dict
    monitoring_enabled: bool = False
    alert_needs_verification: bool = False
    baseline_ready: bool = False
    imported_local: bool = False


class ProfileStateIn(BaseModel):
    payload: dict
    monitoring_enabled: bool | None = None
    alert_needs_verification: bool | None = None


class ApplicationIn(BaseModel):
    job_id: int
    status: str
    note: str = ""


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: int
    status: str
    note: str = ""
    updated_at: datetime | None = None


class LocalImportIn(BaseModel):
    profile: dict | None = None
    shortlist: dict | None = None
    force: bool = False


class NotificationOut(BaseModel):
    id: int
    event_type: str
    reason: str
    job_id: int | None = None
    evidence: dict = Field(default_factory=dict)
    created_at: datetime | None = None
    read_at: datetime | None = None
    outbox_status: str | None = None

