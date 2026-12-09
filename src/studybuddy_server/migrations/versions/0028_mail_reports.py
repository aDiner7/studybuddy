"""School mail as the student's agent reports it (decision 2026-09-13):
one row per message that concerns a class, subject and sender and a
summary, never a body. The agent submits it; Today shows it.

Revision ID: 0028
Revises: 0027
"""
from alembic import op

revision = "0028"
down_revision = "0027"

SQL = """
CREATE TABLE mail_reports (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    message_key text NOT NULL,                  -- the agent's message id, or a hash of sender+subject+time
    sender      text NOT NULL,
    subject     text NOT NULL,
    received_at timestamptz NOT NULL,
    category    text NOT NULL CHECK (category IN ('exam','deadline','schedule','grade','admin','other')),
    summary     text NOT NULL,
    action      text,                           -- what the agent proposes to do, for the student to hand back
    link        text,                           -- the message in the student's own mail client
    reported_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, message_key)
);
SELECT private_table('mail_reports');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE mail_reports")
