"""Add P1.1 typed extraction and evidence columns.

Revision ID: 0002_p11_extraction_fields
Revises: 0001_baseline
Create Date: 2026-12-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0002_p11_extraction_fields"
down_revision: Union[str, Sequence[str], None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JOB_COLUMNS = [
    sa.Column("salary_period", sa.String(16)),
    sa.Column("salary_compensation", sa.String(32)),
    sa.Column("salary_bonus", sa.String(16)),
    sa.Column("salary_raw", sa.Text()),
    sa.Column("work_mode", sa.String(32)),
    sa.Column("work_location", sa.String(255)),
    sa.Column("overseas_application", sa.String(16), server_default="unknown", nullable=False),
    sa.Column("overseas_employment", sa.String(16), server_default="unknown", nullable=False),
    sa.Column("uzbekistan_eligibility", sa.String(16), server_default="unknown", nullable=False),
    sa.Column("relocation", sa.String(16), server_default="unknown", nullable=False),
    sa.Column("visa_coe_support", sa.String(16), server_default="unknown", nullable=False),
    sa.Column("payment_contract_eligibility", sa.String(16), server_default="unknown", nullable=False),
    sa.Column("jlpt_level", sa.String(8)),
    sa.Column("english_requirement", sa.String(16)),
    sa.Column("graduation_cohort", sa.String(16)),
    sa.Column("experience_min_years", sa.Float()),
    sa.Column("seniority", sa.String(32)),
    sa.Column("experience_kind", sa.String(32)),
    sa.Column("employment_type", sa.String(32)),
    sa.Column("working_hours", sa.String(128)),
    sa.Column("start_date", sa.Date()),
    sa.Column("deadline", sa.Date()),
    sa.Column("deadline_status", sa.String(16)),
]

FACT_COLUMNS = [
    sa.Column("raw_value", sa.Text()),
    sa.Column("json_path", sa.String(255)),
    sa.Column("structured_value", sa.Text()),
    sa.Column("extraction_method", sa.String(32)),
    sa.Column("claim_kind", sa.String(16)),
    sa.Column("status", sa.String(16)),
    sa.Column("observed_at", sa.DateTime(timezone=True)),
]


def _add_missing(table: str, columns: list[sa.Column]) -> None:
    existing = {col["name"] for col in inspect(op.get_bind()).get_columns(table)}
    for column in columns:
        if column.name not in existing:
            op.add_column(table, column)


def upgrade() -> None:
    _add_missing("jobs", JOB_COLUMNS)
    _add_missing("job_facts", FACT_COLUMNS)
    op.execute("UPDATE jobs SET graduation_cohort = graduate_year WHERE graduation_cohort IS NULL AND graduate_year IS NOT NULL")
    op.execute("UPDATE jobs SET overseas_employment = overseas_ok WHERE overseas_employment = 'unknown' AND overseas_ok IN ('yes', 'no')")


def downgrade() -> None:
    for column in reversed(FACT_COLUMNS):
        op.drop_column("job_facts", column.name)
    for column in reversed(JOB_COLUMNS):
        op.drop_column("jobs", column.name)
