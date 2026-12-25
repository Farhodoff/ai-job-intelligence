from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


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
    last_seen_at: datetime | None
    closed_at: datetime | None


class JobDetailOut(JobOut):
    description_text: str
    labels: dict
    facts: list[FactOut]


class JobListOut(BaseModel):
    total: int
    items: list[JobOut]


class IngestRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    finished_at: datetime | None
    status: str
    trigger: str
    stats: dict
    error: str | None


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


class SearchOut(BaseModel):
    query: str
    items: list[JobOut] = Field(default_factory=list)
