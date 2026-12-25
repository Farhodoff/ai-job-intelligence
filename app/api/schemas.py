from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    field: str
    value: str
    confidence: float
    quote: str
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
    remote_level: str | None
    overseas_ok: str
    overseas_conflict: bool
    japanese_level: str | None
    graduate_year: str | None
    is_new_grad: bool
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
