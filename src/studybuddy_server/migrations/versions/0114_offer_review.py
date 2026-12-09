"""StudyBuddy Careers acts when an offer comes (plan 2026-10-12, step 7): a work item of kind offer_review, staged for the
student's own agent on a job's first offer, and `expedites`, the applications the student asked to move faster.

Revision ID: 0114
Revises: 0113
"""
from alembic import op

revision = "0114"
down_revision = "0113"

KINDS = ("'notes', 'homework', 'mock_exam', 'review', 'resume_critique', 'tailored_resume', 'application_answers', "
         "'resume_rewrite', 'job_fit', 'syllabus', 'find_posting', 'interview_prep'")

UP = f"""
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}, 'offer_review'));
CREATE TABLE expedites (
    student_id  uuid NOT NULL,
    lead_key    text NOT NULL,
    sent_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, lead_key),
    FOREIGN KEY (student_id, lead_key) REFERENCES job_leads (student_id, lead_key) ON DELETE CASCADE
);
SELECT private_table('expedites');
"""

DOWN = f"""
DROP TABLE expedites;
DELETE FROM work_items WHERE kind = 'offer_review';
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}));
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
