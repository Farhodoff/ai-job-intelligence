"""Baseline schema compatible with the existing application database.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0001_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    if "sources" not in tables:
        op.create_table(
            "sources",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("slug", sa.String(64), nullable=False, unique=True),
            sa.Column("name", sa.String(128), nullable=False),
            sa.Column("base_url", sa.String(255), nullable=False),
        )
    if "ingest_runs" not in tables:
        op.create_table(
            "ingest_runs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("finished_at", sa.DateTime(timezone=True)),
            sa.Column("status", sa.String(32)),
            sa.Column("trigger", sa.String(32)),
            sa.Column("stats", JSONB()),
            sa.Column("error", sa.Text()),
        )
    if "raw_snapshots" not in tables:
        op.create_table(
            "raw_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id"), nullable=False),
            sa.Column("ingest_run_id", sa.Integer(), sa.ForeignKey("ingest_runs.id")),
            sa.Column("url", sa.String(1024), nullable=False),
            sa.Column("external_id", sa.String(255), nullable=False),
            sa.Column("content_hash", sa.String(64), nullable=False),
            sa.Column("html", sa.Text(), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("http_status", sa.Integer(), nullable=False),
            sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
    if "jobs" not in tables:
        op.create_table(
            "jobs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id"), nullable=False),
            sa.Column("external_id", sa.String(255), nullable=False),
            sa.Column("url", sa.String(1024), nullable=False),
            sa.Column("title", sa.String(512), nullable=False),
            sa.Column("company", sa.String(255), nullable=False),
            sa.Column("location", sa.String(255)),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("miss_count", sa.Integer(), nullable=False),
            sa.Column("salary_min", sa.Integer()),
            sa.Column("salary_max", sa.Integer()),
            sa.Column("salary_currency", sa.String(8)),
            sa.Column("remote_level", sa.String(32)),
            sa.Column("overseas_ok", sa.String(16), nullable=False),
            sa.Column("overseas_conflict", sa.Boolean(), nullable=False),
            sa.Column("japanese_level", sa.String(32)),
            sa.Column("graduate_year", sa.String(16)),
            sa.Column("is_new_grad", sa.Boolean(), nullable=False),
            sa.Column("stack", JSONB(), nullable=False),
            sa.Column("description_text", sa.Text(), nullable=False),
            sa.Column("labels", JSONB(), nullable=False),
            sa.Column("duplicate_of_id", sa.Integer(), sa.ForeignKey("jobs.id")),
            sa.Column("last_seen_at", sa.DateTime(timezone=True)),
            sa.Column("closed_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("source_id", "external_id", name="uq_job_source_external"),
        )
    if "job_facts" not in tables:
        op.create_table(
            "job_facts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id"), nullable=False),
            sa.Column("field", sa.String(64), nullable=False),
            sa.Column("value", sa.Text(), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("quote", sa.Text(), nullable=False),
            sa.Column("source_url", sa.String(1024), nullable=False),
        )
    if "job_embeddings" not in tables:
        op.create_table(
            "job_embeddings",
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id"), primary_key=True),
            sa.Column("embedding", Vector(1536), nullable=False),
        )


def downgrade() -> None:
    # Baseline is not reversed automatically; existing data must be preserved.
    pass
