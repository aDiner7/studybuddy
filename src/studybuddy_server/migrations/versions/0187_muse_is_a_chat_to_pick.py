"""Muse is a chat to pick (decision 2026-11-22, StudyBuddy runs in Muse, ChatGPT and Claude): setup saves Muse as the
student's chat, as it saves Claude and ChatGPT, so the check that 0082 narrowed to the two admits Muse again.
The default stays Claude, and no saved choice changes.

Revision ID: 0187
Revises: 0186
"""
from alembic import op

revision = "0187"
down_revision = "0186"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences DROP CONSTRAINT preferences_agent_check")
    op.execute("ALTER TABLE preferences ADD CONSTRAINT preferences_agent_check "
               "CHECK (agent IN ('muse', 'claude', 'chatgpt'))")


def downgrade() -> None:
    op.execute("UPDATE preferences SET agent = 'claude' WHERE agent = 'muse'")
    op.execute("ALTER TABLE preferences DROP CONSTRAINT preferences_agent_check")
    op.execute("ALTER TABLE preferences ADD CONSTRAINT preferences_agent_check CHECK (agent IN ('claude', 'chatgpt'))")
