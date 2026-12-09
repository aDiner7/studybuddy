"""Careers, slice 1 (decisions 2026-10-01: StudyBuddy gets a Careers tab; the agent
reads LinkedIn's job emails from the Gmail it is connected to).

`preferences.careers_on` is the student's switch, off until they turn it on.
`job_leads` is one row per job per student: what the agent read in a job
email (title, company, place, the job's link, which alert) or what the
student pasted, with the posting's words only for a paste. Never an email's
body. The link is kept to show; nothing on the server requests it.

Revision ID: 0064
Revises: 0063
"""
from alembic import op

revision = "0064"
down_revision = "0063"

UP = """
ALTER TABLE preferences ADD COLUMN careers_on boolean NOT NULL DEFAULT false;
CREATE TABLE job_leads (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    lead_key    text NOT NULL,                  -- li:<LinkedIn job id>, else h:/p: and a hash
    title       text NOT NULL,
    company     text NOT NULL DEFAULT '',
    place       text NOT NULL DEFAULT '',
    link        text,
    alert       text,                           -- the alert's name, as the email gives it
    source      text NOT NULL CHECK (source IN ('alert', 'paste')),
    posting     text,                           -- the posting's words: a paste only
    received_at timestamptz NOT NULL,
    reported_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, lead_key)
);
SELECT private_table('job_leads');
"""

DOWN = """
DROP TABLE job_leads;
ALTER TABLE preferences DROP COLUMN careers_on;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
