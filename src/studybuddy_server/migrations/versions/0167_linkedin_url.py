"""The student's own LinkedIn profile link (decision 2026-11-03, one Connections tab): for the agent's
signatures and drafts only. No agent opens it (decision 2026-10-01), and StudyBuddy keeps no LinkedIn login.

Revision ID: 0167
Revises: 0166
"""
from alembic import op

revision = "0167"
down_revision = "0166"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN linkedin_url text")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN linkedin_url")
