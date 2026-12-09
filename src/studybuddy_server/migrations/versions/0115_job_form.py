"""StudyBuddy reads a Greenhouse application form's questions before the sitting (plan 2026-10-13, step 13): the
questions, sorted, and the student's answers to the ones only they can give, kept on the job.

Revision ID: 0115
Revises: 0114
"""
from alembic import op

revision = "0115"
down_revision = "0114"


def upgrade() -> None:
    op.execute("ALTER TABLE job_leads ADD COLUMN form jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE job_leads DROP COLUMN form")
