"""The Google permissions a grant carries are stored with it.

Docs at sign-in (2026-09-25): sign-in asks for `drive.file` alone, and
Calendar writes and the recordings inbox are an opt-in extra, so one
student's grant can be narrower than another's. Each feature runs only on
the permission it needs. NULL is a grant from before this column: the full
set every connection asked for until now.

Revision ID: 0047
Revises: 0046
"""
from alembic import op

revision = "0047"
down_revision = "0046"


def upgrade() -> None:
    op.execute("ALTER TABLE student_secrets ADD COLUMN google_scopes text")


def downgrade() -> None:
    op.execute("ALTER TABLE student_secrets DROP COLUMN google_scopes")
