"""A deck or a reading the student uploaded is theirs alone (2026-09-30).

Slides and readings stay in `uploads` when filed, with their text: the
lecture table is wrong for them (mock exams and the week's summary lean on
lectures) and `course_materials` belongs to the whole section. So `kind`
takes a third value, and a filed material carries the hash the night stages
its note under, unique for the student: one text, one note.

Revision ID: 0062
Revises: 0061
"""
from alembic import op

revision = "0062"
down_revision = "0061"

SQL = """
ALTER TABLE uploads DROP CONSTRAINT uploads_kind_check;
ALTER TABLE uploads ADD CONSTRAINT uploads_kind_check CHECK (kind IN ('lecture', 'syllabus', 'material'));
ALTER TABLE uploads ADD COLUMN content_hash text;
CREATE UNIQUE INDEX uploads_material_once ON uploads (student_id, content_hash)
    WHERE state = 'filed' AND kind = 'material';
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("""
        DROP INDEX uploads_material_once;
        DELETE FROM uploads WHERE kind = 'material';
        ALTER TABLE uploads DROP COLUMN content_hash;
        ALTER TABLE uploads DROP CONSTRAINT uploads_kind_check;
        ALTER TABLE uploads ADD CONSTRAINT uploads_kind_check CHECK (kind IN ('lecture', 'syllabus'));
    """)
