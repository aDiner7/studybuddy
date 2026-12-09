"""Starter code uploaded beside an assignment (00-inbox/2026-11-03-code-project-homework-spec.md, slice 3): a zip
or a source file is held as `starter` until it is filed with its assignment, whose brief then carries its files. It
is never filed on its own, so it never reaches the Uploaded list.

Revision ID: 0159
Revises: 0158
"""
from alembic import op

revision = "0159"
down_revision = "0158"

SQL = """
ALTER TABLE uploads DROP CONSTRAINT uploads_kind_check;
ALTER TABLE uploads ADD CONSTRAINT uploads_kind_check
    CHECK (kind IN ('lecture', 'syllabus', 'material', 'assignment', 'starter'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("""
        DELETE FROM uploads WHERE kind = 'starter';
        ALTER TABLE uploads DROP CONSTRAINT uploads_kind_check;
        ALTER TABLE uploads ADD CONSTRAINT uploads_kind_check CHECK (kind IN ('lecture', 'syllabus', 'material', 'assignment'));
    """)
