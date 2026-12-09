"""The Drive folders the mirror files a student's work into, remembered.

`StudyBuddy / <term> / <course> / Lectures|Homework|Mock exams` is walked by name
on every mirror and its ids were thrown away, so nothing could link to the
folder that holds a student's work. One row per folder worth a link: `root`
(the StudyBuddy folder), `term` (this term's), or a course code (that course's).
Refreshed every mirror: the StudyBuddy folder is found by name wherever it was
moved; a term or course folder renamed or moved out of the tree is rebuilt
empty, as before, and the link follows the rebuilt one. Private to the
student, so in their export and gone with their account.

Revision ID: 0041
Revises: 0040
"""
from alembic import op

revision = "0041"
down_revision = "0040"

SQL = """
CREATE TABLE drive_folders (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    scope      text NOT NULL,
    folder_id  text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, scope)
);
SELECT private_table('drive_folders');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE drive_folders")
