"""StudyBuddy Careers prepares the student for each interview it records (plan 2026-10-12, step 5): a work item of kind
interview_prep, staged for the student's own agent on a job's first interview.

Revision ID: 0112
Revises: 0111
"""
from alembic import op

revision = "0112"
down_revision = "0111"

KINDS = ("'notes', 'homework', 'mock_exam', 'review', 'resume_critique', 'tailored_resume', 'application_answers', "
         "'resume_rewrite', 'job_fit', 'syllabus', 'find_posting'")


def upgrade() -> None:
    op.execute("ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check")
    op.execute(f"ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}, 'interview_prep'))")
    # When StudyBuddy first learned an outcome, which a second report of it never moves (Codex, PR 209 pass 2): the
    # prep split's cutoff. recorded_at moves with each report and orders the marks.
    op.execute("ALTER TABLE job_outcomes ADD COLUMN first_recorded_at timestamptz")
    op.execute("UPDATE job_outcomes SET first_recorded_at = recorded_at")
    op.execute("ALTER TABLE job_outcomes ALTER COLUMN first_recorded_at SET DEFAULT now(), "
               "ALTER COLUMN first_recorded_at SET NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE job_outcomes DROP COLUMN first_recorded_at")
    op.execute("DELETE FROM work_items WHERE kind = 'interview_prep'")
    op.execute("ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check")
    op.execute(f"ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}))")
