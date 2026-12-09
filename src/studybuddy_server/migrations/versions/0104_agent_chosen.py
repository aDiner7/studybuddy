"""When the student picked their chat app (Ari's walkthrough, 2026-10-10: `preferences.agent` defaults to
claude, so step 2 showed Claude's steps to a ChatGPT student before they chose). NULL until they pick; every
row that exists today is set, so no one already set up is asked again.

Revision ID: 0104
Revises: 0103
"""
from alembic import op

revision = "0104"
down_revision = "0103"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN agent_chosen_at timestamptz")
    op.execute("UPDATE preferences SET agent_chosen_at = updated_at")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN agent_chosen_at")
