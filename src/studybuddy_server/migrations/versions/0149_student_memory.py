"""The student's agents share one memory (decision 2026-10-26): one short line per thing the student told an agent
and wants remembered, read by every whoami. A line the agent filed waits for the student's Use on StudyBuddy's own site;
one the student wrote there is used at once. Private like every table that names a student, so an account's
deletion takes it.

Revision ID: 0149
Revises: 0148
"""
from alembic import op

revision = "0149"
down_revision = "0148"

UP = """
CREATE TABLE student_memory (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind       text NOT NULL CHECK (kind IN ('fact', 'preference', 'goal', 'constraint')),
    text       text NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
    source     text NOT NULL CHECK (source IN ('school', 'careers', 'ask', 'settings')),
    state      text NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'used')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX student_memory_by_student ON student_memory (student_id, updated_at DESC);
SELECT private_table('student_memory');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE student_memory")
