"""What a student handed StudyBuddy on the Upload page (2026-09-30).

A file or a pasted transcript waits here, read to text, with StudyBuddy's guess
of what it is, until the student has checked the guess: nothing is filed
before that. Filing a lecture moves it to `recordings`, which is its record
from then on, and deletes the row. A filed syllabus keeps its row with the
text gone, because `course_materials` belongs to the whole section and says
nothing about who handed it in. A file StudyBuddy will not take is a row too, so
the page can say why once. The night clears whatever was never filed.
Private to the student, so in their export and gone with their account.

Revision ID: 0058
Revises: 0057
"""
from alembic import op

revision = "0058"
down_revision = "0057"

SQL = """
CREATE TABLE uploads (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    filename   text NOT NULL CHECK (length(filename) BETWEEN 1 AND 200),
    state      text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'refused', 'filed')),
    kind       text CHECK (kind IN ('lecture', 'syllabus')),
    course_id  uuid REFERENCES courses(id),
    day        date,
    why        text NOT NULL DEFAULT '',
    words      integer NOT NULL DEFAULT 0,
    text       text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (state = 'refused' OR kind IS NOT NULL)
);
CREATE INDEX uploads_by_student ON uploads (student_id, created_at);
SELECT private_table('uploads');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE uploads")
