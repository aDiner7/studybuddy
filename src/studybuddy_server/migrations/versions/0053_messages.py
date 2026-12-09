"""What StudyBuddy says to a student (decision 2026-09-29, the Inbox): one-way,
in-app only. A message to everyone is a row per student, written when it is
sent, so a student who signs up later does not get it and Done is each
student's own. Private to the student, so in their export and gone with
their account.

Revision ID: 0053
Revises: 0052
"""
from alembic import op

revision = "0053"
down_revision = "0052"

SQL = """
CREATE TABLE messages (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    batch      uuid NOT NULL,
    body       text NOT NULL CHECK (length(btrim(body)) BETWEEN 1 AND 2000),
    sent_at    timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz,
    done_at    timestamptz
);
CREATE INDEX messages_student_sent ON messages (student_id, sent_at);
SELECT private_table('messages');
-- One-way in the database as well as the routes: the app may read its own
-- rows and stamp Done, never write a message (security review, 2026-09-29).
REVOKE INSERT, UPDATE, DELETE ON messages FROM studybuddy_app;
GRANT UPDATE (done_at) ON messages TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE messages")
