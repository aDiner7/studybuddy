"""Later on Careers' new jobs (decision 2026-10-26, Up next in streams): `job_leads.deferred_at` is when the student
put a new job off, so it goes to the back of the one-at-a-time queue instead of being decided now.

Revision ID: 0151
Revises: 0150
"""
from alembic import op

revision = "0151"
down_revision = "0150"


def upgrade() -> None:
    op.execute("ALTER TABLE job_leads ADD COLUMN deferred_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE job_leads DROP COLUMN deferred_at")
