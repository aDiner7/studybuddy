"""A syllabus reading per student (decision 2026-10-02).

Until now a course had one reading, `courses.current_extract_id`, and the
whole section shared it. A student's own reading hangs off their enrolment,
so it reaches no one else in the section. Null means the student has none
and the section's pooled one applies (`extraction.READING_ID`). Nothing
sets it yet: this is the column alone.

Revision ID: 0075
Revises: 0074
"""
from alembic import op

revision = "0075"
down_revision = "0074"


def upgrade() -> None:
    op.execute("ALTER TABLE enrolments ADD COLUMN extract_id uuid REFERENCES course_extracts(id)")


def downgrade() -> None:
    op.execute("ALTER TABLE enrolments DROP COLUMN extract_id")
