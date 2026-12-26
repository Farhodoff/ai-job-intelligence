"""P2.2 auth sessions, user state, monitoring snapshots and outbox.

Revision ID: 0005_p22_auth_monitoring
Revises: 0004_p13_hybrid_search
Create Date: 2026-12-26
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "0005_p22_auth_monitoring"
down_revision: Union[str, Sequence[str], None] = "0004_p13_hybrid_search"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    tables = _tables()
    if "users" not in tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("is_owner", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_users_email", "users", ["email"], unique=True)
    if "auth_sessions" not in tables:
        op.create_table(
            "auth_sessions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False),
            sa.Column("csrf_token", sa.String(64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
        )
        op.create_index("ix_auth_sessions_user", "auth_sessions", ["user_id"])
    if "user_profiles" not in tables:
        op.create_table(
            "user_profiles",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("name", sa.String(64), nullable=False, server_default="default"),
            sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
            sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("alert_needs_verification", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("baseline_ready", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("imported_local", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_evaluated_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "name", name="uq_user_profile_name"),
        )
    if "user_applications" not in tables:
        op.create_table(
            "user_applications",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id"), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "job_id", name="uq_user_application_job"),
        )
    if "match_snapshots" not in tables:
        op.create_table(
            "match_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("profile_id", sa.Integer(), sa.ForeignKey("user_profiles.id"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id"), nullable=False),
            sa.Column("eligibility", sa.String(32), nullable=False),
            sa.Column("salary_min", sa.Integer()),
            sa.Column("salary_max", sa.Integer()),
            sa.Column("deadline", sa.Date()),
            sa.Column("work_mode", sa.String(32)),
            sa.Column("job_status", sa.String(32), nullable=False),
            sa.Column("fingerprint", sa.String(64), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("profile_id", "job_id", name="uq_match_snapshot_job"),
        )
    if "notifications" not in tables:
        op.create_table(
            "notifications",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("profile_id", sa.Integer(), sa.ForeignKey("user_profiles.id"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id")),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default="{}"),
            sa.Column("ingest_run_id", sa.Integer()),
            sa.Column("job_version", sa.String(64)),
            sa.Column("read_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])
    if "notification_outbox" not in tables:
        op.create_table(
            "notification_outbox",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("notification_id", sa.Integer(), sa.ForeignKey("notifications.id"), nullable=False),
            sa.Column("idempotency_key", sa.String(255), nullable=False),
            sa.Column("channel", sa.String(32), nullable=False, server_default="local"),
            sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_retry_at", sa.DateTime(timezone=True)),
            sa.Column("last_error", sa.Text()),
            sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("sent_at", sa.DateTime(timezone=True)),
            sa.UniqueConstraint("idempotency_key", name="uq_outbox_idempotency"),
        )
        op.create_index("ix_outbox_status_retry", "notification_outbox", ["status", "next_retry_at"])


def downgrade() -> None:
    tables = _tables()
    if "notification_outbox" in tables:
        op.drop_table("notification_outbox")
    if "notifications" in tables:
        op.drop_table("notifications")
    if "match_snapshots" in tables:
        op.drop_table("match_snapshots")
    if "user_applications" in tables:
        op.drop_table("user_applications")
    if "user_profiles" in tables:
        op.drop_table("user_profiles")
    if "auth_sessions" in tables:
        op.drop_table("auth_sessions")
    if "users" in tables:
        op.drop_table("users")
