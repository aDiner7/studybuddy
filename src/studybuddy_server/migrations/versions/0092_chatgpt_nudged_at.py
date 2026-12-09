"""ChatGPT is sent on until the queue is done (decision 2026-10-04).

`preferences.nudged_at`: when StudyBuddy's page in ChatGPT last sent the ask again. One
statement takes it, so two StudyBuddy pages open in one chat send once, not twice (Codex).

Revision ID: 0092
Revises: 0091
"""
from alembic import op

revision = "0092"
down_revision = "0091"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN nudged_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN nudged_at")
