"""Muse is retired (decision 2026-10-03): it cannot hold the StudyBuddy page that
Claude and ChatGPT show, so the agents are Claude and ChatGPT alone.

A saved Muse preference becomes Claude, Claude is the default, and the check
admits only the two. The `studybuddy-muse` client (0044) goes with its codes and
tokens, so a Muse connection stops working.

Revision ID: 0082
Revises: 0081
"""
from alembic import op

revision = "0082"
down_revision = "0081"


def upgrade() -> None:
    op.execute("UPDATE preferences SET agent = 'claude' WHERE agent = 'muse'")
    op.execute("ALTER TABLE preferences ALTER COLUMN agent SET DEFAULT 'claude'")
    op.execute("ALTER TABLE preferences DROP CONSTRAINT preferences_agent_check")
    op.execute("ALTER TABLE preferences ADD CONSTRAINT preferences_agent_check CHECK (agent IN ('claude', 'chatgpt'))")
    # Its codes and tokens reference it, so they go first (as 0044's downgrade).
    op.execute("DELETE FROM oauth_codes WHERE client_id = 'studybuddy-muse'; "
               "DELETE FROM connector_tokens WHERE client_id = 'studybuddy-muse'; "
               "DELETE FROM oauth_clients WHERE client_id = 'studybuddy-muse'")


def downgrade() -> None:
    op.execute("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) "
               "VALUES ('studybuddy-muse', 'Muse', '[\"https://agent.meta.ai/api/hatch/oauth/callback\"]'::jsonb) "
               "ON CONFLICT (client_id) DO NOTHING")
    op.execute("ALTER TABLE preferences DROP CONSTRAINT preferences_agent_check")
    op.execute("ALTER TABLE preferences ADD CONSTRAINT preferences_agent_check CHECK (agent IN ('muse', 'claude', 'chatgpt'))")
    op.execute("ALTER TABLE preferences ALTER COLUMN agent SET DEFAULT 'muse'")
