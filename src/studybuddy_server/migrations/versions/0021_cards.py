"""Spaced-repetition cards (decision 2026-09-07): one per quiz question
of a note's latest version, scheduled by SM-2, private to the student.

Revision ID: 0021
Revises: 0020
"""
from alembic import op

revision = "0021"
down_revision = "0020"

SQL = """
CREATE TABLE cards (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    item_id       uuid NOT NULL REFERENCES work_items(id) ON DELETE CASCADE,
    card_hash     text NOT NULL,                 -- item + question: one card per question
    question      text NOT NULL,
    answer        text NOT NULL,
    ease          real NOT NULL DEFAULT 2.5,
    interval_days integer NOT NULL DEFAULT 0,
    repetitions   integer NOT NULL DEFAULT 0,
    due_on        date NOT NULL DEFAULT CURRENT_DATE,
    last_grade    integer,
    reviewed_at   timestamptz,
    retired       boolean NOT NULL DEFAULT false,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, card_hash)
);
CREATE INDEX cards_due ON cards (student_id, due_on) WHERE NOT retired;
SELECT private_table('cards');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE cards")
