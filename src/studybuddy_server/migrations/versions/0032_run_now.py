"""A run the student asked for, not the clock (2026-09-15).

The trial found that pasting the Canvas token stored it and started
nothing, so a new account sat empty until 01:00 the next morning, which
reads as a broken product on the day someone signs up. The first ingest
is now a job like any other, kind 'now', claimed by the same worker under
the same lease. One per student per campus date, so the button cannot
queue a pile of them, and the nightly row is untouched.

Revision ID: 0032
Revises: 0031
"""
from alembic import op

revision = "0032"
down_revision = "0031"


def upgrade() -> None:
    op.execute("ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check")
    op.execute("ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('night', 'now'))")


def downgrade() -> None:
    op.execute("DELETE FROM jobs WHERE kind = 'now'")
    op.execute("ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check")
    op.execute("ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('night'))")
