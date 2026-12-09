"""Careers: what the student's agent says it filled in an application
(decision 2026-10-01, the student's agent fills an application, and the
student submits it; item 6).

`job_leads.fill`: the names of the fields the agent says it filled and
left, whether it attached the resume, why it stopped, and when. Names of
fields, never what was typed. It is the agent's word; StudyBuddy sees no form.

Revision ID: 0074
Revises: 0073
"""
from alembic import op

revision = "0074"
down_revision = "0073"


def upgrade() -> None:
    op.execute("ALTER TABLE job_leads ADD COLUMN fill jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE job_leads DROP COLUMN fill")
