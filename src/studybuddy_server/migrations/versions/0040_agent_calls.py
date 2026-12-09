"""What the student's agent did, as StudyBuddy saw it (tasks/agent-call-log-plan.md).

An agent that goes quiet is already noticed (connector_tokens.last_used).
One that ran and failed was not: a refused submit went back to the agent and
nowhere else. One row per tools/call: the tool, whether StudyBuddy took it, and
StudyBuddy's own refusal text. Never an argument, never the work, never a result. Private to the student,
so in their export and gone with their account.

Revision ID: 0040
Revises: 0039
"""
from alembic import op

revision = "0040"
down_revision = "0039"

SQL = """
CREATE TABLE agent_calls (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    at         timestamptz NOT NULL DEFAULT now(),
    tool       text NOT NULL,
    ok         boolean NOT NULL,
    error      text,
    item_id    uuid,
    client     text NOT NULL DEFAULT ''
);
CREATE INDEX agent_calls_student_at ON agent_calls (student_id, at);
SELECT private_table('agent_calls');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE agent_calls")
