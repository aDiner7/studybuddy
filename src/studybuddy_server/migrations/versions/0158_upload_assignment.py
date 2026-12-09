"""An uploaded assignment (00-inbox/2026-11-03-code-project-homework-spec.md,
slice 1): a homework PDF that never reached Canvas is filed under a class and
a due date and becomes a homework item. `kind` takes a fourth value; `day` is
its due date, and `content_hash` the item's source hash.

Revision ID: 0158
Revises: 0157
"""
from alembic import op

revision = "0158"
down_revision = "0157"

SQL = """
ALTER TABLE uploads DROP CONSTRAINT uploads_kind_check;
ALTER TABLE uploads ADD CONSTRAINT uploads_kind_check CHECK (kind IN ('lecture', 'syllabus', 'material', 'assignment'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("""
        DELETE FROM uploads WHERE kind = 'assignment';
        ALTER TABLE uploads DROP CONSTRAINT uploads_kind_check;
        ALTER TABLE uploads ADD CONSTRAINT uploads_kind_check CHECK (kind IN ('lecture', 'syllabus', 'material'));
    """)
