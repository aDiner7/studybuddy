"""What the page and the student tell StudyBuddy (decision 2026-09-17).

client_errors: a script error in the student's browser, with its place
(file path, line, column, tab) and the browser's own message, and no page
content. feedback: what the student typed into the dashboard's form.
Both private to the student, so both are in their export and go with
their account. The 07:00 check counts them as the owner role.

Revision ID: 0039
Revises: 0038
"""
from alembic import op

revision = "0039"
down_revision = "0038"

SQL = """
CREATE TABLE client_errors (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    at         timestamptz NOT NULL DEFAULT now(),
    message    text NOT NULL,
    source     text NOT NULL DEFAULT '',
    line       integer,
    col        integer,
    tab        text NOT NULL DEFAULT '',
    agent      text NOT NULL DEFAULT ''
);
CREATE INDEX client_errors_at ON client_errors (at);
SELECT private_table('client_errors');

CREATE TABLE feedback (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    at         timestamptz NOT NULL DEFAULT now(),
    verdict    text NOT NULL DEFAULT '',
    body       text NOT NULL DEFAULT '',
    tab        text NOT NULL DEFAULT ''
);
CREATE INDEX feedback_at ON feedback (at);
SELECT private_table('feedback');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE feedback; DROP TABLE client_errors")
