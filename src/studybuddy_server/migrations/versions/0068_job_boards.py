"""Careers, slice 4, T11 (plan 2026-10-01): a lead's full posting from the
company's own public board.

`job_boards` remembers which public board a company keeps, or that it keeps
none of the three StudyBuddy reads. It is shared, not a student's: a company's
board is public and says nothing of who looked. A lead gains the posting's
address on that board, the title it was matched to there, where its words
came from, and when a board was last looked for.

Revision ID: 0068
Revises: 0067
"""
from alembic import op

revision = "0068"
down_revision = "0067"

UP = """
CREATE TABLE job_boards (
    company_key text PRIMARY KEY,               -- the company's name, lower case, letters and digits
    vendor      text CHECK (vendor IN ('greenhouse', 'lever', 'ashby')),   -- NULL: none of the three
    slug        text CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    checked_at  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE job_leads ADD COLUMN posting_url text, ADD COLUMN posting_source text CHECK (posting_source IN ('board')),
                      ADD COLUMN posting_title text, ADD COLUMN board_tried_at timestamptz;
"""

DOWN = """
ALTER TABLE job_leads DROP COLUMN posting_url, DROP COLUMN posting_source, DROP COLUMN posting_title,
                      DROP COLUMN board_tried_at;
DROP TABLE job_boards;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
