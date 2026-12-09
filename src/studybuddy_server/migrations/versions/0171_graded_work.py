"""StudyBuddy keeps a student's school record (decision 2026-11-10): one row per assignment the student had, with its
dates, score, rubric and comments, kept for the life of the account. canvas_snapshots is a mirror of what Canvas
says tonight; this table is what Canvas once said, and nothing deletes from it but the account's deletion.

`rubric` and `comments` NULL with `detail_fetched_at` NULL mean unknown (only the score was read); `[]` means read
and empty. Private like every table that names a student.

Revision ID: 0171
Revises: 0170
"""
from alembic import op

revision = "0171"
down_revision = "0170"

UP = """
CREATE TABLE graded_work (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id           uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id            uuid NOT NULL REFERENCES courses(id),
    canvas_assignment_id bigint NOT NULL,
    name                 text,
    due_at               timestamptz,
    submitted_at         timestamptz,
    graded_at            timestamptz,
    score                numeric,
    points_possible      numeric,
    rubric               jsonb,
    comments             jsonb,
    detail_fetched_at    timestamptz,
    fetched_at           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, canvas_assignment_id)
);
SELECT private_table('graded_work');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE graded_work")
