"""The form code's claims (decision 2026-11-04): for each emailed code a form asked for, the claim StudyBuddy opened
for it — the job, the board, the sender domain and the window — and, once the agent reports it, which message's
code was used, by its sender and received time. The code itself is never kept: it goes from the student's Gmail
to the form through their agent. The table is the audit, so nothing here is updated but the spending of a claim.

Revision ID: 0162
Revises: 0161
"""
from alembic import op

revision = "0162"
down_revision = "0161"

UP = """
CREATE TABLE form_code_claims (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    student_id     uuid NOT NULL,
    lead_key       text NOT NULL,
    client         text NOT NULL DEFAULT '',
    vendor         text NOT NULL,
    sender_domain  text NOT NULL,
    requested_at   timestamptz NOT NULL DEFAULT now(),
    expires_at     timestamptz NOT NULL,
    used_at        timestamptz,
    found_sender   text,
    found_received timestamptz,
    FOREIGN KEY (student_id, lead_key) REFERENCES job_leads (student_id, lead_key) ON DELETE CASCADE
);
CREATE INDEX form_code_claims_student ON form_code_claims (student_id, lead_key, requested_at);
SELECT private_table('form_code_claims');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE form_code_claims")
