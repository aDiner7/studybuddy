"""A course's chapters as one Google Doc (the artifact's "All lectures in
one doc", to print before a final): the mirror keeps one per course per
student, replaced when any chapter changes.

Revision ID: 0027
Revises: 0026
"""
from alembic import op

revision = "0027"
down_revision = "0026"

SQL = """
CREATE TABLE course_docs (
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_code   text NOT NULL,                 -- bare, upper-case
    doc_id        text NOT NULL,
    doc_url       text NOT NULL,
    mirrored_hash text NOT NULL,                 -- of the document's Markdown
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, course_code)
);
SELECT private_table('course_docs');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE course_docs")
