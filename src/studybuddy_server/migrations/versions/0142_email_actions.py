"""One-click actions taken from an account email (G2 activation, 2026-10-22).

The night-not-scheduled email carries a one-click link that schedules the
student's nightly run at the default hour (app.py `/email/schedule`). One row
per (student, kind) makes that link single-use and idempotent: the first
click records the action and sets the hour, a second lands on the same row
and changes nothing. Private to the student and exported with the account
(account.EXPORTED).

Revision ID: 0142
Revises: 0141
"""
from alembic import op

revision = "0142"
down_revision = "0141"

UP = """
CREATE TABLE email_actions (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind       text NOT NULL CHECK (char_length(kind) BETWEEN 1 AND 40),
    at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, kind)
);
SELECT private_table('email_actions');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE email_actions")
