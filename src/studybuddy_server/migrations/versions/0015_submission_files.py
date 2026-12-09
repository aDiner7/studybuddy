"""Built documents (hosted-behavior §9): the PDF or Word rendering of a
submission, or the compiled PDF of a LaTeX draft and its log, built on
first request and kept. Private, like the submission.

Revision ID: 0015
Revises: 0014
"""
from alembic import op

revision = "0015"
down_revision = "0014"

SQL = """
CREATE TABLE submission_files (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    submission_id uuid NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    format        text NOT NULL CHECK (format IN ('pdf', 'docx', 'log')),
    bytes         bytea NOT NULL,
    built_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (submission_id, format)
);
SELECT private_table('submission_files');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE submission_files")
