"""When the student's agent last offered them overnight runs, and when they said no (Ari, 2026-11-23): every chat
opens a conversation with whoami now, so the offer came in every conversation. whoami holds it back 14 days after an
offer and a semester (120 days) after a no, as the lecture offer is held (0176).

Revision ID: 0190
Revises: 0189
"""
from alembic import op

revision = "0190"
down_revision = "0189"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN night_offered_at timestamptz, "
               "ADD COLUMN night_declined_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN night_offered_at, DROP COLUMN night_declined_at")
