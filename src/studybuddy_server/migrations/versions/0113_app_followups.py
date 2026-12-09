"""StudyBuddy Careers follows up an application that has heard nothing (plan 2026-10-12, step 6): one note a sent
application, to someone known at the company. `app_followups` keeps who it was offered to, when, and when the
student sent it, so it is offered once.

Revision ID: 0113
Revises: 0112
"""
from alembic import op

revision = "0113"
down_revision = "0112"

UP = """
CREATE TABLE app_followups (
    student_id  uuid NOT NULL,
    lead_key    text NOT NULL,
    ref         text NOT NULL,
    offered_at  timestamptz NOT NULL DEFAULT now(),
    drafted_at  timestamptz,
    sent_at     timestamptz,
    PRIMARY KEY (student_id, lead_key),
    FOREIGN KEY (student_id, lead_key) REFERENCES job_leads (student_id, lead_key) ON DELETE CASCADE
);
SELECT private_table('app_followups');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE app_followups")
