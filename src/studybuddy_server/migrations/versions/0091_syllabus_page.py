"""A course's Canvas syllabus page, kept once per text (decision 2026-10-04).

A syllabus that is the course's own page has no Canvas file, so the unique key
on (course_id, canvas_file_id, content_hash) cannot hold it: two nights at once
could keep it twice. Its rows are `syllabus_page`, unique per course and text.

Revision ID: 0091
Revises: 0090
"""
from alembic import op

revision = "0091"
down_revision = "0090"


def upgrade() -> None:
    op.execute("CREATE UNIQUE INDEX course_materials_syllabus_page ON course_materials (course_id, content_hash) "
               "WHERE kind = 'syllabus_page'")


def downgrade() -> None:
    op.execute("DROP INDEX course_materials_syllabus_page")
