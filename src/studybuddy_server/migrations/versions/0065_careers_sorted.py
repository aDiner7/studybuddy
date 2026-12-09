"""Careers, slice 2 (decision 2026-10-01, Jev scores job postings on the
server, and Haiku stands behind it): the lead-level cut.

`preferences.careers_profile` is the search the student describes: field,
roles, places, kinds of role, graduation. `job_leads.score` is the sorter's
answer for one lead, `score_version` the model, the question set and the
search it was sorted against (a lead is sorted again when any of them
changes), and `label` the student's own yes or no, kept for the test that
decides between Jev and Haiku. `tried_version` and `tried_at` say the sorter
was asked, answer or none, so a lead it cannot answer is asked about once a
night and not on every report.

Revision ID: 0065
Revises: 0064
"""
from alembic import op

revision = "0065"
down_revision = "0064"

UP = """
ALTER TABLE preferences ADD COLUMN careers_profile jsonb;
ALTER TABLE job_leads ADD COLUMN score jsonb, ADD COLUMN score_version text, ADD COLUMN scored_at timestamptz,
                      ADD COLUMN label boolean, ADD COLUMN tried_version text, ADD COLUMN tried_at timestamptz;
"""

DOWN = """
ALTER TABLE job_leads DROP COLUMN score, DROP COLUMN score_version, DROP COLUMN scored_at, DROP COLUMN label,
                      DROP COLUMN tried_version, DROP COLUMN tried_at;
ALTER TABLE preferences DROP COLUMN careers_profile;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
