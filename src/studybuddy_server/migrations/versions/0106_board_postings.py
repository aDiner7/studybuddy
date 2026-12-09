"""Careers watches public job boards (plan 2026-10-11, F1).

`board_postings` keeps the early-career postings the night's sweep read on
the watched boards (Greenhouse, Lever, Ashby). Like `job_boards` it is
shared, not a student's: a public posting says nothing of who looked. A lead
may now come from a board, with its posting already attached.

Revision ID: 0106
Revises: 0105
"""
from alembic import op

revision = "0106"
down_revision = "0105"

UP = """
CREATE TABLE board_postings (
    url        text PRIMARY KEY CHECK (url LIKE 'https://%'),
    vendor     text NOT NULL CHECK (vendor IN ('greenhouse', 'lever', 'ashby')),
    slug       text NOT NULL CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    company    text NOT NULL,
    title      text NOT NULL,
    place      text NOT NULL DEFAULT '',
    posting    text NOT NULL,
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX board_postings_first_seen ON board_postings (first_seen);
ALTER TABLE job_leads DROP CONSTRAINT job_leads_source_check;
ALTER TABLE job_leads ADD CONSTRAINT job_leads_source_check CHECK (source IN ('alert', 'paste', 'board'));
"""

DOWN = """
DELETE FROM job_leads WHERE source = 'board';
ALTER TABLE job_leads DROP CONSTRAINT job_leads_source_check;
ALTER TABLE job_leads ADD CONSTRAINT job_leads_source_check CHECK (source IN ('alert', 'paste'));
DROP TABLE board_postings;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
