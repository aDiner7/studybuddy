"""Connect Google (hosted-behavior §3 step 10, §8, §9): the refresh token
already has its encrypted column; this adds its state, so a grant that
Google has revoked (seven days, while the app is unverified) shows as a
reconnect banner rather than a silent stop.

Revision ID: 0016
Revises: 0015
"""
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.execute("ALTER TABLE student_secrets ADD COLUMN google_status text "
               "CHECK (google_status IN ('ok', 'broken')), ADD COLUMN google_email text")


def downgrade() -> None:
    op.execute("ALTER TABLE student_secrets DROP COLUMN google_status, DROP COLUMN google_email")
