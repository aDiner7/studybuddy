"""A person's LinkedIn profile link, and the LinkedIn message the agent wrote for the student to paste (decision
2026-10-19, hiring-manager messages). The link is kept for the student to open, never opened by an agent; the
message is the student's draft until they send it.

Revision ID: 0133
Revises: 0132
"""
from alembic import op

revision = "0133"
down_revision = "0132"


def upgrade() -> None:
    op.execute("ALTER TABLE people ADD COLUMN linkedin_url text; "
               "ALTER TABLE outreach ADD COLUMN message text CHECK (char_length(message) <= 1200)")


def downgrade() -> None:
    op.execute("ALTER TABLE outreach DROP COLUMN message; ALTER TABLE people DROP COLUMN linkedin_url")
