"""Careers: the second cut is the student's own agent's (decision
2026-10-01, the student's agent answers the resume checklist and the fit).

`work_items.kind` takes one kind more, `job_fit`: one full posting to read
against the student's resume. The agent answers it with submit_job_fit and
writes no document, so an item of this kind never has a submission: its
answer is kept on the lead, where the second cut has always been read
from, and the item is deleted once answered.

Revision ID: 0072
Revises: 0071
"""
from alembic import op

revision = "0072"
down_revision = "0071"

KINDS = ("'notes', 'homework', 'mock_exam', 'review', 'resume_critique', 'tailored_resume', 'application_answers', "
         "'resume_rewrite'")

UP = f"""
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}, 'job_fit'));
"""

DOWN = f"""
DELETE FROM work_items WHERE kind = 'job_fit';
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}));
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
