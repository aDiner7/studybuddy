"""Careers: the critique as edits the student accepts (decision 2026-10-01,
the critique is edits the student accepts, and the agent writes the accepted
resume in LaTeX).

`edits` on the student's one resume row: the changes their agent proposed
(`was`, `now`, `why`), and for each the student's answer (`take`: true,
false, or null for not decided) and the words they filled its blanks with
(`fills`). On the resume's own row because the edits are of that resume's
words and go when the words change, and because the Careers page already
reads the row.

`work_items.kind` takes one kind more, `resume_rewrite`: the resume with
the edits the student took, which their agent writes and StudyBuddy sets in
LaTeX.

Revision ID: 0070
Revises: 0069
"""
from alembic import op

revision = "0070"
down_revision = "0069"

KINDS = "'notes', 'homework', 'mock_exam', 'review', 'resume_critique', 'tailored_resume', 'application_answers'"

UP = f"""
ALTER TABLE resumes ADD COLUMN edits jsonb;
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}, 'resume_rewrite'));
"""

DOWN = f"""
DELETE FROM work_items WHERE kind = 'resume_rewrite';
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}));
ALTER TABLE resumes DROP COLUMN edits;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
