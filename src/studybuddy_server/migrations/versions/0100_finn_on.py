"""The classes Finn works on (plan 2026-10-08): `enrolments.finn_on`, the student's own
switch per class. Off, the night stages no notes, drafts or mock exams for it and list_work
offers none; the class stays on Today and its syllabus is still read. On by default, so no
one's nights change until they untick a class.

Revision ID: 0100
Revises: 0099
"""
from alembic import op

revision = "0100"
down_revision = "0099"


def upgrade() -> None:
    op.execute("ALTER TABLE enrolments ADD COLUMN finn_on boolean NOT NULL DEFAULT true")


def downgrade() -> None:
    op.execute("ALTER TABLE enrolments DROP COLUMN finn_on")
