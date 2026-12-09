"""Find the posting (decision 2026-10-03): a lead's posting may have been found
by the student's own agent on the employer's own site, as well as on a public
board StudyBuddy reads; and `find_posting` is the item that asks the agent to.

Revision ID: 0087
Revises: 0086
"""
from alembic import op

revision = "0087"
down_revision = "0086"

KINDS = ("'notes', 'homework', 'mock_exam', 'review', 'resume_critique', 'tailored_resume', 'application_answers', "
         "'resume_rewrite', 'job_fit', 'syllabus'")

UP = f"""
ALTER TABLE job_leads DROP CONSTRAINT job_leads_posting_source_check;
ALTER TABLE job_leads ADD CONSTRAINT job_leads_posting_source_check CHECK (posting_source IN ('board', 'agent'));
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}, 'find_posting'));
"""

DOWN = f"""
DELETE FROM work_items WHERE kind = 'find_posting';
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}));
UPDATE job_leads SET posting = NULL, posting_url = NULL, posting_source = NULL WHERE posting_source = 'agent';
ALTER TABLE job_leads DROP CONSTRAINT job_leads_posting_source_check;
ALTER TABLE job_leads ADD CONSTRAINT job_leads_posting_source_check CHECK (posting_source IN ('board'));
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
