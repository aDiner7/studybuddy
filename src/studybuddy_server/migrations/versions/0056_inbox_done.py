"""Done on every Inbox line (decision 2026-09-30, one Inbox): a Canvas
announcement and StudyBuddy's own warnings have no row of their own to stamp, so
a student's Done on one is a key here. A warning's key names what it is
about (the token's expiry date, the classes missing a syllabus, the parked
item), so a new one shows again. Private to the student, so in their export
and gone with their account.

Revision ID: 0056
Revises: 0055
"""
from alembic import op

revision = "0056"
down_revision = "0055"

SQL = """
CREATE TABLE inbox_done (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    key        text NOT NULL CHECK (length(key) BETWEEN 1 AND 80),
    done_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, key)
);
SELECT private_table('inbox_done');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE inbox_done")
