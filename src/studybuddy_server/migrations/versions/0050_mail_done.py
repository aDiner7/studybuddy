"""School mail the student has dealt with (Ari, 2026-09-28): Done on a line
stamps it, Today stops showing it, and the agent reporting the same message
again the next night leaves the stamp alone.

Revision ID: 0050
Revises: 0049
"""
from alembic import op

revision = "0050"
down_revision = "0049"


def upgrade() -> None:
    op.execute("ALTER TABLE mail_reports ADD COLUMN done_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE mail_reports DROP COLUMN done_at")
