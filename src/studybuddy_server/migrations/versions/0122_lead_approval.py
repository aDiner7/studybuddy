"""The student's yes to send one application (decision 2026-10-17, StudyBuddy sends what the student approved): when,
from where (the Outbox page or the chat), and a fingerprint of the answers they saw, so any change after it voids it.

Revision ID: 0122
Revises: 0121
"""
from alembic import op

revision = "0122"
down_revision = "0121"


def upgrade() -> None:
    op.execute("ALTER TABLE job_leads ADD COLUMN approval jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE job_leads DROP COLUMN approval")
