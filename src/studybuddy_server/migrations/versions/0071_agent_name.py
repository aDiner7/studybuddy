"""The student names their agent (decision 2026-10-01).

`preferences.agent_name` is what the student calls their agent: null until
they choose, and null reads as Finn (studybuddy_server.naming). The check is the
length the form keeps to, so no other writer can store a paragraph.

Revision ID: 0071
Revises: 0070
"""
from alembic import op

revision = "0071"
down_revision = "0070"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN agent_name text CHECK (char_length(agent_name) BETWEEN 1 AND 24)")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN agent_name")
