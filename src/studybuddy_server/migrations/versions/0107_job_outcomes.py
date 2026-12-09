"""Careers measures interviews per hour (plan 2026-10-12, M1).

`job_outcomes` keeps what an employer answered to one of the student's
applications, as the student's own agent read it in their mail or as the
student said: interview, assessment, rejected, offer or none. The sender and
the subject only, never a body. A job may gather several (an interview, then
an offer); the student's own marks replace the agent's for that job.

Revision ID: 0107
Revises: 0106
"""
from alembic import op

revision = "0107"
down_revision = "0106"

UP = """
CREATE TABLE job_outcomes (
    student_id  uuid NOT NULL,
    lead_key    text NOT NULL,
    outcome     text NOT NULL CHECK (outcome IN ('interview', 'assessment', 'rejected', 'offer', 'none')),
    by_whom     text NOT NULL CHECK (by_whom IN ('agent', 'student')),
    sender      text NOT NULL DEFAULT '',
    subject     text NOT NULL DEFAULT '',
    at          timestamptz NOT NULL,           -- the first time this answer came (its first email)
    last_at     timestamptz NOT NULL,           -- the latest time it came: which answer is newest
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, lead_key, outcome, by_whom),
    FOREIGN KEY (student_id, lead_key) REFERENCES job_leads (student_id, lead_key) ON DELETE CASCADE
);
SELECT private_table('job_outcomes');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE job_outcomes")
