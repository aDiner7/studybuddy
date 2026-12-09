"""Finn remembers the student's chats (decision 2026-10-03): each question asked
in the Ask window on the StudyBuddy page in Claude, with the answer, kept 30 days so a
reload, another device or a later week picks the conversation up. Private like
every table that names a student, so an account's deletion takes it. Only the
question and the answer: never the page text the ask was sent with.

Revision ID: 0081
Revises: 0080
"""
from alembic import op

revision = "0081"
down_revision = "0080"

UP = """
CREATE TABLE ask_turns (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    asked_at   timestamptz NOT NULL DEFAULT now(),
    question   text NOT NULL,
    answer     text NOT NULL,
    tab        text NOT NULL DEFAULT ''
);
CREATE INDEX ask_turns_by_student ON ask_turns (student_id, asked_at);
SELECT private_table('ask_turns');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE ask_turns")
