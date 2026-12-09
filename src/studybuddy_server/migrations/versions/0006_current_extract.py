"""The course points at its current extract. Newest-by-created_at was
wrong once a syllabus reverted to an earlier text: the cache hit for the
old text must make it current again.

Revision ID: 0006
Revises: 0005
"""
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("ALTER TABLE courses ADD COLUMN current_extract_id uuid REFERENCES course_extracts(id)")
    op.execute(
        "UPDATE courses co SET current_extract_id = (SELECT id FROM course_extracts x "
        "WHERE x.course_id = co.id ORDER BY created_at DESC LIMIT 1)")


def downgrade() -> None:
    op.execute("ALTER TABLE courses DROP COLUMN current_extract_id")
