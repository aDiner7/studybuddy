"""The student's agent reports bugs to StudyBuddy (plan 2026-10-04).

`feedback.source`: 'web' for the dashboard's form, 'agent' for a report the agent
made of its own accord, 'student' for one the student asked it to make.
`feedback.client`: the OAuth client the server knows made it, never the agent's word.
`feedback.tool`: the StudyBuddy tool or page the report is about.

Revision ID: 0093
Revises: 0092
"""
from alembic import op

revision = "0093"
down_revision = "0092"


def upgrade() -> None:
    op.execute("ALTER TABLE feedback ADD COLUMN source text NOT NULL DEFAULT 'web', "
               "ADD COLUMN client text NOT NULL DEFAULT '', ADD COLUMN tool text NOT NULL DEFAULT ''")


def downgrade() -> None:
    op.execute("ALTER TABLE feedback DROP COLUMN source, DROP COLUMN client, DROP COLUMN tool")
