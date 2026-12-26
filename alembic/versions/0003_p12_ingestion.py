"""Add P1.2 ingestion lifecycle, queue, and history columns.

Revision ID: 0003_p12_ingestion
Revises: 0002_p11_extraction_fields
Create Date: 2026-12-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0003_p12_ingestion"
down_revision: Union[str, Sequence[str], None] = "0002_p11_extraction_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set[str]:
    return {col["name"] for col in inspect(op.get_bind()).get_columns(table)}


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def _add_missing(table: str, columns: list[sa.Column]) -> None:
    existing = _columns(table)
    for column in columns:
        if column.name not in existing:
            op.add_column(table, column)


def upgrade() -> None:
    _add_missing(
        "ingest_runs",
        [
            sa.Column("queued_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("source_slug", sa.String(64)),
            sa.Column("max_jobs", sa.Integer()),
            sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
            sa.Column("lease_owner", sa.String(64)),
            sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
            sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
            sa.Column("error_type", sa.String(32)),
        ],
    )
    _add_missing(
        "jobs",
        [
            sa.Column("canonical_url", sa.String(1024)),
            sa.Column("consecutive_misses", sa.Integer(), server_default="0", nullable=False),
            sa.Column("content_hash", sa.String(64)),
            sa.Column("extraction_version", sa.String(32)),
            sa.Column("first_seen_at", sa.DateTime(timezone=True)),
            sa.Column("last_checked_at", sa.DateTime(timezone=True)),
            sa.Column("last_changed_at", sa.DateTime(timezone=True)),
        ],
    )
    _add_missing("job_facts", [sa.Column("is_current", sa.Boolean(), server_default=sa.true(), nullable=False)])

    op.execute("UPDATE jobs SET status = 'active' WHERE status = 'open'")
    op.execute("UPDATE jobs SET consecutive_misses = miss_count WHERE consecutive_misses = 0 AND miss_count <> 0")
    op.execute("UPDATE jobs SET first_seen_at = created_at WHERE first_seen_at IS NULL")
    op.execute("UPDATE jobs SET last_checked_at = last_seen_at WHERE last_checked_at IS NULL")
    op.execute("UPDATE jobs SET last_changed_at = updated_at WHERE last_changed_at IS NULL")
    op.execute(
        """
        UPDATE jobs
        SET canonical_url = regexp_replace(lower(url), '/$', '')
        WHERE canonical_url IS NULL
        """
    )
    op.execute("UPDATE job_facts SET is_current = true WHERE is_current IS NULL")
    op.execute("UPDATE ingest_runs SET queued_at = started_at WHERE queued_at IS NULL")

    tables = _tables()
    if "source_leases" not in tables:
        op.create_table(
            "source_leases",
            sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id"), primary_key=True),
            sa.Column("run_id", sa.Integer(), sa.ForeignKey("ingest_runs.id"), nullable=False),
            sa.Column("owner", sa.String(64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "worker_heartbeats" not in tables:
        op.create_table(
            "worker_heartbeats",
            sa.Column("worker_id", sa.String(64), primary_key=True),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_run_id", sa.Integer()),
            sa.Column("status", sa.String(32), nullable=False, server_default="idle"),
        )

    inspector = inspect(op.get_bind())
    job_indexes = {idx["name"] for idx in inspector.get_indexes("jobs")}
    if "ix_jobs_status" not in job_indexes:
        op.create_index("ix_jobs_status", "jobs", ["status"])
    run_indexes = {idx["name"] for idx in inspector.get_indexes("ingest_runs")}
    if "ix_ingest_runs_status" not in run_indexes:
        op.create_index("ix_ingest_runs_status", "ingest_runs", ["status"])
    uniques = {uq["name"] for uq in inspector.get_unique_constraints("jobs")}
    if "uq_job_source_canonical_url" not in uniques:
        op.create_unique_constraint("uq_job_source_canonical_url", "jobs", ["source_id", "canonical_url"])


def downgrade() -> None:
    pass
