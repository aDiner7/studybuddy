"""Setup's calendar page can be skipped (decision 2026-10-01).

`preferences.calendar_skipped` is true once the student has pressed Skip on
the calendar page: the wizard moves on without a feed, and Today keeps
offering the two Add buttons until one exists.

Revision ID: 0066
Revises: 0065
"""
from alembic import op

revision = "0066"
down_revision = "0065"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN calendar_skipped boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN calendar_skipped")
