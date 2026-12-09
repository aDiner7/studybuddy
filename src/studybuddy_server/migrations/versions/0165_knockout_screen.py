"""The knock-out screen's record on a job (decision 2026-11-08, spec
item 11: ~/workspace/studybuddy-manual-test/GOOD-BAD-UGLY.md).

`job_leads.knockout` is the latest screen of the job's form questions
against the student's stored facts, as careers_knockout computes it:
{state, at, checked, conflicts, flags, overridden, overrides}. It is
written when the form's questions are registered and again at hand-out;
the gates at pack-writing always recompute from the questions and facts
as they now stand, so the column is the record, never the authority.
The student's overrides live in it (`overrides`, each with the conflicts
it overrode), so an override is kept on the job it belongs to.

Revision ID: 0165
Revises: 0164
"""
from alembic import op

revision = "0165"
down_revision = "0164"

UP = """
ALTER TABLE job_leads ADD COLUMN knockout jsonb;
"""

DOWN = """
ALTER TABLE job_leads DROP COLUMN knockout;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
