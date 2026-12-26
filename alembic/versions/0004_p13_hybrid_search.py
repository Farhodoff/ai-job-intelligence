"""Add P1.3 semantic embeddings and trigram search support.

Revision ID: 0004_p13_hybrid_search
Revises: 0003_p12_ingestion
Create Date: 2026-12-26
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy import inspect

revision: str = "0004_p13_hybrid_search"
down_revision: Union[str, Sequence[str], None] = "0003_p12_ingestion"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {idx["name"] for idx in inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    if "job_semantic_embeddings" not in _tables():
        op.create_table(
            "job_semantic_embeddings",
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id"), primary_key=True),
            sa.Column("embedding", Vector(384), nullable=True),
            sa.Column("model_name", sa.String(128), nullable=False),
            sa.Column("model_revision", sa.String(64), nullable=False),
            sa.Column("embedding_version", sa.String(32), nullable=False),
            sa.Column("dimension", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="unknown"),
            sa.Column("error", sa.Text()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
    existing = _indexes("job_semantic_embeddings") if "job_semantic_embeddings" in _tables() else set()
    if "ix_job_semantic_embeddings_status" not in existing:
        op.create_index("ix_job_semantic_embeddings_status", "job_semantic_embeddings", ["status"])
    if "ix_job_semantic_embeddings_version" not in existing:
        op.create_index("ix_job_semantic_embeddings_version", "job_semantic_embeddings", ["embedding_version"])
    job_indexes = _indexes("jobs")
    if "ix_jobs_title_trgm" not in job_indexes:
        op.execute("CREATE INDEX ix_jobs_title_trgm ON jobs USING gin (title gin_trgm_ops)")
    if "ix_jobs_company_trgm" not in job_indexes:
        op.execute("CREATE INDEX ix_jobs_company_trgm ON jobs USING gin (company gin_trgm_ops)")
    if "ix_jobs_description_trgm" not in job_indexes:
        op.execute(
            "CREATE INDEX ix_jobs_description_trgm ON jobs USING gin (description_text gin_trgm_ops)"
        )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_jobs_description_trgm")
    op.execute("DROP INDEX IF EXISTS ix_jobs_company_trgm")
    op.execute("DROP INDEX IF EXISTS ix_jobs_title_trgm")
    if "job_semantic_embeddings" in _tables():
        op.drop_table("job_semantic_embeddings")
