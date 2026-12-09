"""StudyBuddy Careers drafts the interview's two emails on time (plan 2026-10-13, step 14): when the interview is and
who it is with, as the invite says, kept on the interview's outcome; and each scheduling reply and thank-you
offered, drafted and sent, so each is offered once.

Revision ID: 0117
Revises: 0116
"""
from alembic import op

revision = "0117"
down_revision = "0116"

UP = """
ALTER TABLE job_outcomes ADD COLUMN interview_at timestamptz, ADD COLUMN interviewers text[] NOT NULL DEFAULT '{}';
CREATE TABLE interview_emails (
    student_id  uuid NOT NULL,
    lead_key    text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('schedule', 'thanks')),
    person      text NOT NULL DEFAULT '',
    drafted_at  timestamptz,
    sent_at     timestamptz,
    PRIMARY KEY (student_id, lead_key, kind, person),
    FOREIGN KEY (student_id, lead_key) REFERENCES job_leads (student_id, lead_key) ON DELETE CASCADE
);
SELECT private_table('interview_emails');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE interview_emails; ALTER TABLE job_outcomes DROP COLUMN interview_at, DROP COLUMN interviewers")
