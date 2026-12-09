"""What the student's agent learnt about a company before writing for it (decision 2026-10-19, company research):
a short note and the public pages it came from, one per company, reused for 30 days. Private (row security), in
the account export, deleted with the student.

Revision ID: 0130
Revises: 0129
"""
from alembic import op

revision = "0130"
down_revision = "0129"

UP = """
CREATE TABLE company_notes (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    company_key text NOT NULL,
    company     text NOT NULL,
    note        text NOT NULL CHECK (char_length(note) BETWEEN 1 AND 4000),
    sources     text[] NOT NULL DEFAULT '{}',
    read_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, company_key)
);
SELECT private_table('company_notes');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE company_notes")
