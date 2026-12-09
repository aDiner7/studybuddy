"""When the student's agent found a job's posting closed (plan 2026-10-19, T1, from career-ops): the job leaves the
week and nothing more is written for it, while its drafts, its fit answers and the student's own marks stay.

Revision ID: 0123
Revises: 0122
"""
from alembic import op

revision = "0123"
down_revision = "0122"


def upgrade() -> None:
    op.execute("ALTER TABLE job_leads ADD COLUMN closed_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE job_leads DROP COLUMN closed_at")
