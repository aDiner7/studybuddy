"""When Muse last offered the student the lecture walkthrough, and when they said no to it (Ari, 2026-11-16):
whoami offers it again 14 days after an offer and a semester (120 days) after a no.

Revision ID: 0176
Revises: 0175
"""
from alembic import op

revision = "0176"
down_revision = "0175"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN lectures_offered_at timestamptz, "
               "ADD COLUMN lectures_declined_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN lectures_offered_at, DROP COLUMN lectures_declined_at")
