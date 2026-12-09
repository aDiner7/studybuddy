"""Mail between Ari and a student's agent (decision 2026-11-04): Ari writes `to_agent` from the owner
CLI, the agent answers or writes first `from_agent` through message_studybuddy. Private to the student, so in
their export and gone with their account. The app role writes only the agent's side: it inserts
`from_agent` rows, stamps a message of Ari's answered, and nothing else.

Revision ID: 0160
Revises: 0159
"""
from alembic import op

revision = "0160"
down_revision = "0159"

SQL = """
CREATE TABLE agent_mail (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    direction   text NOT NULL CHECK (direction IN ('to_agent', 'from_agent')),
    body        text NOT NULL CHECK (length(btrim(body)) BETWEEN 1 AND 4000),
    reply_to    uuid REFERENCES agent_mail(id) ON DELETE SET NULL,
    client      text NOT NULL DEFAULT '',
    sent_at     timestamptz NOT NULL DEFAULT now(),
    answered_at timestamptz,          -- a to_agent message the agent answered
    seen_at     timestamptz           -- a from_agent message Ari has read
);
CREATE INDEX agent_mail_student_sent ON agent_mail (student_id, sent_at);
SELECT private_table('agent_mail');
REVOKE INSERT, UPDATE, DELETE ON agent_mail FROM studybuddy_app;
GRANT INSERT (student_id, direction, body, reply_to, client) ON agent_mail TO studybuddy_app;
GRANT UPDATE (answered_at) ON agent_mail TO studybuddy_app;
CREATE POLICY agent_writes_its_side ON agent_mail AS RESTRICTIVE FOR INSERT TO studybuddy_app
    WITH CHECK (direction = 'from_agent');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE agent_mail")
