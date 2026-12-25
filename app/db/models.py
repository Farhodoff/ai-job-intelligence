from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.config import get_settings


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    base_url: Mapped[str] = mapped_column(String(255), nullable=False)

    jobs: Mapped[list["Job"]] = relationship(back_populates="source")


class IngestRun(Base):
    __tablename__ = "ingest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="running")
    trigger: Mapped[str] = mapped_column(String(32), default="manual")
    stats: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class RawSnapshot(Base):
    __tablename__ = "raw_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), nullable=False)
    ingest_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_runs.id"))
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    html: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source_id", "external_id", name="uq_job_source_external"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    company: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="open")
    miss_count: Mapped[int] = mapped_column(Integer, default=0)
    salary_min: Mapped[int | None] = mapped_column(Integer)
    salary_max: Mapped[int | None] = mapped_column(Integer)
    salary_currency: Mapped[str | None] = mapped_column(String(8))
    salary_period: Mapped[str | None] = mapped_column(String(16))
    salary_compensation: Mapped[str | None] = mapped_column(String(32))
    salary_bonus: Mapped[str | None] = mapped_column(String(16))
    salary_raw: Mapped[str | None] = mapped_column(Text)
    remote_level: Mapped[str | None] = mapped_column(String(32))
    work_mode: Mapped[str | None] = mapped_column(String(32))
    work_location: Mapped[str | None] = mapped_column(String(255))
    overseas_ok: Mapped[str] = mapped_column(String(16), default="unknown")
    overseas_conflict: Mapped[bool] = mapped_column(Boolean, default=False)
    overseas_application: Mapped[str] = mapped_column(String(16), default="unknown")
    overseas_employment: Mapped[str] = mapped_column(String(16), default="unknown")
    uzbekistan_eligibility: Mapped[str] = mapped_column(String(16), default="unknown")
    relocation: Mapped[str] = mapped_column(String(16), default="unknown")
    visa_coe_support: Mapped[str] = mapped_column(String(16), default="unknown")
    payment_contract_eligibility: Mapped[str] = mapped_column(String(16), default="unknown")
    japanese_level: Mapped[str | None] = mapped_column(String(32))
    jlpt_level: Mapped[str | None] = mapped_column(String(8))
    english_requirement: Mapped[str | None] = mapped_column(String(16))
    graduate_year: Mapped[str | None] = mapped_column(String(16))
    graduation_cohort: Mapped[str | None] = mapped_column(String(16))
    is_new_grad: Mapped[bool] = mapped_column(Boolean, default=False)
    experience_min_years: Mapped[float | None] = mapped_column(Float)
    seniority: Mapped[str | None] = mapped_column(String(32))
    experience_kind: Mapped[str | None] = mapped_column(String(32))
    employment_type: Mapped[str | None] = mapped_column(String(32))
    working_hours: Mapped[str | None] = mapped_column(String(128))
    start_date: Mapped[date | None] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)
    deadline_status: Mapped[str | None] = mapped_column(String(16))
    stack: Mapped[list] = mapped_column(JSONB, default=list)
    description_text: Mapped[str] = mapped_column(Text, default="")
    labels: Mapped[dict] = mapped_column(JSONB, default=dict)
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source: Mapped[Source] = relationship(back_populates="jobs")
    facts: Mapped[list["JobFact"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    embedding: Mapped["JobEmbedding | None"] = relationship(
        back_populates="job", cascade="all, delete-orphan", uselist=False
    )


class JobFact(Base):
    __tablename__ = "job_facts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.7)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    json_path: Mapped[str | None] = mapped_column(String(255))
    structured_value: Mapped[str | None] = mapped_column(Text)
    extraction_method: Mapped[str | None] = mapped_column(String(32))
    claim_kind: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str | None] = mapped_column(String(16))
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str] = mapped_column(String(1024), nullable=False)

    job: Mapped[Job] = relationship(back_populates="facts")


class JobEmbedding(Base):
    __tablename__ = "job_embeddings"

    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), primary_key=True)
    embedding: Mapped[list[float]] = mapped_column(Vector(get_settings().embedding_dim))

    job: Mapped[Job] = relationship(back_populates="embedding")
