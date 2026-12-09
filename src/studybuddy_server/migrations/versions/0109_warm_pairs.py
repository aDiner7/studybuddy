"""StudyBuddy Careers puts a warm message before each application (plan 2026-10-12, W1).

`warm_pairs` keeps the person each job is paired with and when, so the job's hold belongs to that message alone
(Codex, PR 204: a draft must not release it, nor another job's old message). `broker_asks` remembers the companies
where the student was asked who they know.

Revision ID: 0109
Revises: 0108
"""
from alembic import op

revision = "0109"
down_revision = "0108"

UP = """
CREATE TABLE warm_pairs (
    student_id  uuid NOT NULL,
    lead_key    text NOT NULL,
    ref         text NOT NULL,
    paired_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, lead_key),
    FOREIGN KEY (student_id, lead_key) REFERENCES job_leads (student_id, lead_key) ON DELETE CASCADE
);
SELECT private_table('warm_pairs');
CREATE TABLE broker_asks (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    company_key text NOT NULL,
    asked_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, company_key)
);
SELECT private_table('broker_asks');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE broker_asks; DROP TABLE warm_pairs")
