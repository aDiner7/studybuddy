"""Mark self-serve schools so the chooser can label them (decision 2026-10-23).

A university a student adds through the "my school isn't listed" flow is named by
its Canvas host and is not vetted by Ariel the way the seeded set was. The chooser
shows it with an "added by a student" label so nobody mistakes a student-added
host for an institution StudyBuddy verified. `added_by_student` carries that one bit.

Seeded (migration 0138) and every pre-existing row stay `false` — this column is
added with a `false` default and the self-serve INSERT is the only writer that
sets it `true`.

Revision ID: 0139
Revises: 0138
"""
from alembic import op

revision = "0139"
down_revision = "0138"


def upgrade() -> None:
    op.execute("ALTER TABLE universities ADD COLUMN added_by_student boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE universities DROP COLUMN added_by_student")
